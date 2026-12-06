"""Identity-pinned parallel byte-range completion for slow public trace sources."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .download import (check_disk_reserve, validate_remote_identity)


CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+)")
RETRYABLE_HTTP_STATUSES = {408, 429, 500, 502, 503, 504}
BLOCK_BYTES = 1024 * 1024


def _json_write(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(8 * BLOCK_BYTES):
            digest.update(block)
    return digest.hexdigest()


def _identity_from_head(manifest: dict, timeout: int) -> dict:
    url = manifest["url"]
    for attempt in range(8):
        try:
            with urlopen(Request(url, method="HEAD"), timeout=timeout) as response:
                size = int(response.headers.get("Content-Length", "-1"))
                return validate_remote_identity(
                    url, response.geturl(), size, response.headers.get("ETag"),
                    response.headers.get("Last-Modified"), manifest)
        except HTTPError as error:
            if error.code not in RETRYABLE_HTTP_STATUSES or attempt == 7:
                raise
        except (URLError, TimeoutError):
            if attempt == 7:
                raise
        time.sleep(min(2 ** attempt, 16))
    raise AssertionError("HEAD retry loop exited without identity or error")


def _read_content_range(value: str | None, *, requested_start: int,
                        requested_end: int, expected_size: int) -> tuple[int, int]:
    match = CONTENT_RANGE.fullmatch(value or "")
    if match is None:
        raise ValueError("range response lacks a valid Content-Range")
    start, end, total = map(int, match.groups())
    if (start != requested_start or end < start or end > requested_end or
            total != expected_size):
        raise ValueError("range response differs from the pinned object or requested interval")
    return start, end


def _fetch_interval(*, identity: dict, path: Path, start: int, end: int,
                    total: int, timeout: int, max_attempts: int) -> dict:
    expected_length = end - start + 1
    receipt_path = path.with_suffix(path.suffix + ".json")
    if path.exists() and receipt_path.is_file():
        old = json.loads(receipt_path.read_text())
        if (old.get("identity") == identity and old.get("start") == start and
                old.get("end") == end and old.get("bytes") == expected_length and
                path.stat().st_size == expected_length and old.get("sha256") == _sha256(path)):
            return old
        raise ValueError(f"saved range chunk receipt does not match its bytes: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    current_size = path.stat().st_size if path.exists() else 0
    if current_size > expected_length:
        raise ValueError(f"range chunk exceeds its configured size: {path}")
    for attempt in range(max_attempts):
        current_size = path.stat().st_size if path.exists() else 0
        if current_size == expected_length:
            break
        request_start = start + current_size
        headers = {"Range": f"bytes={request_start}-{end}"}
        validator = identity.get("etag") or identity.get("last_modified")
        if validator:
            headers["If-Range"] = validator
        try:
            with urlopen(Request(identity["url"], headers=headers), timeout=timeout) as response:
                if response.geturl() != identity["final_url"]:
                    raise ValueError("range redirect target differs from pinned final URL")
                if response.status != 206:
                    raise ValueError("server did not honor the requested byte range")
                if identity.get("etag") is not None and response.headers.get("ETag") != identity["etag"]:
                    raise ValueError("range response ETag differs from pinned HEAD identity")
                if (identity.get("last_modified") is not None and
                        response.headers.get("Last-Modified") != identity["last_modified"]):
                    raise ValueError("range response Last-Modified differs from pinned HEAD identity")
                _, response_end = _read_content_range(
                    response.headers.get("Content-Range"), requested_start=request_start,
                    requested_end=end, expected_size=total)
                expected_response_bytes = response_end - request_start + 1
                written = 0
                with path.open("ab" if current_size else "wb") as output:
                    while block := response.read(BLOCK_BYTES):
                        output.write(block)
                        written += len(block)
                    output.flush()
                    os.fsync(output.fileno())
                if written != expected_response_bytes:
                    raise ValueError("range response body length differs from Content-Range")
        except HTTPError as error:
            if error.code not in RETRYABLE_HTTP_STATUSES or attempt == max_attempts - 1:
                raise
        except (URLError, TimeoutError, OSError):
            if attempt == max_attempts - 1:
                raise
        if path.stat().st_size < expected_length:
            time.sleep(min(2 ** attempt, 16))
    if not path.is_file() or path.stat().st_size != expected_length:
        raise TimeoutError(f"range chunk remains incomplete after {max_attempts} attempts: {path}")
    record = {"identity": identity, "start": start, "end": end,
              "bytes": expected_length, "sha256": _sha256(path)}
    _json_write(receipt_path, record)
    return record


def complete_partial_with_parallel_ranges(manifest_path: Path, destination: Path, *,
                                          receipt_path: Path, workers: int = 4,
                                          range_bytes: int = 512 * 1024**2,
                                          timeout: int = 120, max_attempts: int = 8,
                                          disk_reserve_bytes: int = 4 * 1024**3) -> dict:
    """Complete an identity-bound partial via ranges; keep its prefix until assembly passes.

    Completed range files and per-range hash receipts survive interruption. The
    existing partial is never changed until all remaining byte intervals have
    matching source validators, exact Content-Range headers, complete lengths,
    and saved SHA-256 values.
    """
    manifest_path, destination = Path(manifest_path), Path(destination)
    receipt_path = Path(receipt_path)
    if type(workers) is not int or not 1 <= workers <= 16:
        raise ValueError("parallel range worker count must be between 1 and 16")
    if type(range_bytes) is not int or range_bytes <= 0:
        raise ValueError("range chunk size must be a positive integer")
    if type(timeout) is not int or timeout <= 0 or type(max_attempts) is not int or max_attempts <= 0:
        raise ValueError("range timeout and retry count must be positive integers")
    manifest = json.loads(manifest_path.read_text())
    identity = _identity_from_head(manifest, timeout)
    expected_size = identity["bytes"]
    partial = destination.with_name(destination.name + ".part")
    partial_meta = destination.with_name(destination.name + ".part.json")
    if not partial.exists() and not partial_meta.exists():
        partial.parent.mkdir(parents=True, exist_ok=True)
        partial.touch()
        _json_write(partial_meta, identity)
    if not partial.is_file() or not partial_meta.is_file():
        raise FileNotFoundError("parallel resume requires a matching partial and identity record")
    if json.loads(partial_meta.read_text()) != identity:
        raise ValueError("partial download remote identity differs from the current HEAD response")
    prefix_size = partial.stat().st_size
    if prefix_size < 0 or prefix_size >= expected_size:
        raise ValueError("partial download must be shorter than the pinned source object")

    range_root = partial.parent / ("." + destination.name + ".parallel_ranges")
    range_root.mkdir(parents=True, exist_ok=True)
    intervals = []
    start = prefix_size
    while start < expected_size:
        end = min(start + range_bytes, expected_size) - 1
        chunk_path = range_root / f"range-{start:016d}-{end:016d}.part"
        intervals.append((start, end, chunk_path))
        start = end + 1
    # Include both range scratch and the temporary assembled file in disk checks.
    temporary_needed = (expected_size - prefix_size) + expected_size
    check_disk_reserve(free_bytes=shutil.disk_usage(partial.parent).free,
                       expected_bytes=temporary_needed,
                       reserve_bytes=disk_reserve_bytes)

    range_records = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_fetch_interval, identity=identity, path=path,
                               start=first, end=last, total=expected_size,
                               timeout=timeout, max_attempts=max_attempts)
                   for first, last, path in intervals]
        for future in as_completed(futures):
            range_records.append(future.result())
    range_records.sort(key=lambda item: item["start"])
    if sum(item["bytes"] for item in range_records) != expected_size - prefix_size:
        raise ValueError("completed byte ranges do not exactly cover the missing suffix")
    for left, right in zip(range_records, range_records[1:]):
        if left["end"] + 1 != right["start"]:
            raise ValueError("completed byte ranges contain a gap or overlap")

    assembled = partial.with_name(partial.name + ".assembled")
    with partial.open("rb") as source, assembled.open("wb") as output:
        while block := source.read(8 * BLOCK_BYTES):
            output.write(block)
        for item in range_records:
            chunk_path = range_root / f"range-{item['start']:016d}-{item['end']:016d}.part"
            if (chunk_path.stat().st_size != item["bytes"] or
                    _sha256(chunk_path) != item["sha256"]):
                raise ValueError("range chunk changed after its source/hash receipt was recorded")
            with chunk_path.open("rb") as chunk:
                while block := chunk.read(8 * BLOCK_BYTES):
                    output.write(block)
        output.flush()
        os.fsync(output.fileno())
    if assembled.stat().st_size != expected_size:
        raise ValueError("assembled partial differs from the exact manifest length")
    assembled_sha256 = _sha256(assembled)
    os.replace(assembled, partial)
    record = {"status": "passed", "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
              "identity": identity, "prefix_bytes": prefix_size,
              "completed_suffix_bytes": expected_size - prefix_size,
              "workers": workers, "range_bytes": range_bytes,
              "ranges": range_records, "assembled_bytes": expected_size,
              "assembled_sha256": assembled_sha256,
              "method": "parallel HTTP Range with If-Range, per-response ETag/Last-Modified/Content-Range validation; final zstd and schema checks follow"}
    _json_write(receipt_path, record)
    shutil.rmtree(range_root)
    return record
