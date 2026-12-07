"""Identity-checked, resumable public trace retrieval."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ZSTD_MAGIC = bytes.fromhex("28b52ffd")
RANGE = re.compile(r"^bytes (\d+)-(\d+)/(\d+)$")
GIB = 1024 ** 3
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}


def check_disk_reserve(*, free_bytes: int, expected_bytes: int,
                       reserve_bytes: int) -> int:
    """Return projected free bytes when an input fits above its disk reserve."""
    values = (free_bytes, expected_bytes, reserve_bytes)
    if any(type(value) is not int or value < 0 for value in values) or expected_bytes == 0:
        raise ValueError("disk budget fields must be nonnegative integers and input size positive")
    projected = free_bytes - expected_bytes
    if projected < reserve_bytes:
        raise OSError(f"less than {reserve_bytes} bytes filesystem reserve after this download")
    return projected


def check_download_budget(*, expected_bytes: int, accounted_bytes: int,
                          free_bytes: int, aggregate_limit_bytes: int = 10 * GIB,
                          disk_reserve_bytes: int = 20 * GIB,
                          safety_bytes: int = 64 * 1024 ** 2) -> dict:
    """Require both the aggregate experiment cap and filesystem free-space reserve."""
    values = (expected_bytes, accounted_bytes, free_bytes, aggregate_limit_bytes,
              disk_reserve_bytes, safety_bytes)
    if any(type(value) is not int or value < 0 for value in values) or expected_bytes == 0:
        raise ValueError("download budget fields must be nonnegative integers and input size positive")
    projected = accounted_bytes + expected_bytes + safety_bytes
    required_free = expected_bytes + disk_reserve_bytes
    if projected > aggregate_limit_bytes:
        raise OSError(f"{aggregate_limit_bytes} byte aggregate scratch gate would be exceeded")
    if free_bytes < required_free:
        raise OSError(f"less than {disk_reserve_bytes} bytes filesystem reserve after the pinned input")
    return {"expected_bytes": expected_bytes, "accounted_before_bytes": accounted_bytes,
            "projected_accounted_bytes": projected,
            "aggregate_limit_bytes": aggregate_limit_bytes,
            "free_before_bytes": free_bytes, "required_free_bytes": required_free,
            "projected_free_bytes": free_bytes - expected_bytes,
            "disk_reserve_bytes": disk_reserve_bytes, "safety_bytes": safety_bytes}


def looks_like_zstd(prefix: bytes) -> bool:
    return prefix.startswith(ZSTD_MAGIC)


def validate_range_response(status: int, content_range: str | None,
                            offset: int, expected_size: int) -> int:
    if offset == 0 and status == 200:
        return expected_size
    match = RANGE.fullmatch(content_range or "")
    if status != 206 or match is None:
        raise ValueError("server did not honor the requested byte range")
    start, end, total = map(int, match.groups())
    if start != offset or total != expected_size or end < start or end >= total:
        raise ValueError("resume response has a different object identity or range")
    return end - start + 1


def validate_remote_identity(url: str, final_url: str, remote_size: int,
                             etag: str | None, modified: str | None,
                             manifest: dict) -> dict:
    """Validate the manifest's pinned HTTPS object identity from a HEAD response."""
    expected_final = manifest.get("final_url", url)
    expected_size = int(manifest["bytes"])
    if (not url.startswith("https://") or final_url != expected_final or
            not final_url.startswith("https://") or remote_size != expected_size):
        raise ValueError("remote URL or size differs from manifest")
    for field, actual in (("etag", etag), ("last_modified", modified)):
        expected = manifest.get(field)
        if expected is not None and actual != expected:
            raise ValueError(f"remote {field} differs from manifest")
    return {"url": url, "final_url": final_url, "bytes": expected_size,
            "etag": etag, "last_modified": modified}


def _atomic_json(path: Path, value: dict) -> None:
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w") as out:
        json.dump(value, out, indent=2, sort_keys=True)
        out.write("\n")
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)


def _hash_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as data:
        while block := data.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def download_trace(manifest_path: Path, destination: Path, *, timeout: int = 30,
                   max_attempts: int = 4,
                   disk_reserve_bytes: int = 20 * GIB) -> dict:
    """Fetch one manifest entry. Completion requires size, magic, and zstd integrity."""
    manifest = json.loads(Path(manifest_path).read_text())
    url = manifest["url"]
    expected_size = int(manifest["bytes"])
    if not url.startswith("https://") or expected_size <= 0:
        raise ValueError("manifest requires HTTPS and a positive byte count")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    partial_meta = destination.with_name(destination.name + ".part.json")
    complete_meta = destination.with_name(destination.name + ".json")

    for head_attempt in range(max_attempts):
        try:
            response_context = urlopen(Request(url, method="HEAD"), timeout=timeout)
        except HTTPError as error:
            if error.code not in RETRYABLE_HTTP_STATUSES or head_attempt == max_attempts - 1:
                raise
            time.sleep(min(2 ** head_attempt, 8))
            continue
        except (URLError, TimeoutError):
            if head_attempt == max_attempts - 1:
                raise
            time.sleep(min(2 ** head_attempt, 8))
            continue
        with response_context as response:
            final_url = response.geturl()
            remote_size = int(response.headers.get("Content-Length", "-1"))
            etag = response.headers.get("ETag")
            modified = response.headers.get("Last-Modified")
        break
    else:
        raise AssertionError("HEAD retry loop exited without returning or raising")
    identity = validate_remote_identity(url, final_url, remote_size, etag, modified, manifest)

    if destination.exists():
        if destination.stat().st_size != expected_size:
            raise ValueError("existing completed file has wrong size")
        if not complete_meta.exists():
            raise ValueError("existing completed file lacks verification metadata")
        meta = json.loads(complete_meta.read_text())
        if any(meta.get(k) != v for k, v in identity.items()):
            raise ValueError("existing completed file has changed remote identity")
        if _hash_file(destination) != meta.get("sha256"):
            raise ValueError("existing completed file has changed content")
        return meta

    offset = partial.stat().st_size if partial.exists() else 0
    if offset:
        if not partial_meta.exists() or json.loads(partial_meta.read_text()) != identity:
            raise ValueError("partial download lacks matching remote identity")
        if not (etag or modified) or offset > expected_size:
            raise ValueError("partial download cannot be safely resumed")
    else:
        _atomic_json(partial_meta, identity)
    if offset < expected_size:
        check_disk_reserve(free_bytes=shutil.disk_usage(destination.parent).free,
                           expected_bytes=expected_size - offset,
                           reserve_bytes=disk_reserve_bytes)

    for attempt in range(max_attempts if offset < expected_size else 0):
        offset = partial.stat().st_size if partial.exists() else 0
        headers = {}
        if offset:
            headers["Range"] = f"bytes={offset}-"
            headers["If-Range"] = etag or modified
        try:
            with urlopen(Request(url, headers=headers), timeout=timeout) as response:
                if response.geturl() != final_url:
                    raise ValueError("redirect target changed during download")
                validate_range_response(response.status, response.headers.get("Content-Range"),
                                        offset, expected_size)
                with partial.open("ab" if offset else "wb") as output:
                    while block := response.read(1024 * 1024):
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
            if partial.stat().st_size == expected_size:
                break
            if partial.stat().st_size > expected_size:
                raise ValueError("download exceeded expected size")
        except (OSError, TimeoutError):
            if attempt == max_attempts - 1:
                raise
        if attempt < max_attempts - 1:
            time.sleep(min(2 ** attempt, 8))
    if not partial.exists() or partial.stat().st_size != expected_size:
        raise ValueError("download ended before the expected byte count")
    with partial.open("rb") as data:
        if not looks_like_zstd(data.read(8)):
            raise ValueError("payload is not a zstd stream")
    subprocess.run(["zstd", "-tq", "--", str(partial)], check=True, timeout=300)
    meta = {**identity, "sha256": _hash_file(partial),
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_revision": manifest.get("source_revision"),
            "license": manifest.get("license", "unverified"),
            "checksum_provenance": "local SHA-256 fingerprint; no publisher checksum supplied"}
    os.replace(partial, destination)
    _atomic_json(complete_meta, meta)
    partial_meta.unlink(missing_ok=True)
    return meta
