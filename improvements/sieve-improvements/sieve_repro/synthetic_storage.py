"""Resolve losslessly compressed local synthetic traces without changing run identity."""

import json
from pathlib import Path

from .trace import validate_oracle_file


def stored_path(raw_path: Path) -> Path:
    """Return the compressed replacement when present, otherwise the raw trace path."""
    raw_path = Path(raw_path)
    compressed = Path(str(raw_path) + ".zst")
    return compressed if compressed.is_file() else raw_path


def load_semantic_trace(path: Path, recipe_path: Path, *, count_unique: bool = False):
    """Validate a stored trace and expose its uncompressed hash as the scientific identity.

    Existing run IDs were built from raw oracleGeneral bytes. Keeping that hash in
    ``sha256`` means changing the storage codec does not create a different workload.
    ``stored_sha256`` and ``stored_bytes`` separately identify the file on disk.
    """
    path, recipe_path = Path(path), Path(recipe_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    if not recipe_path.is_file():
        raise FileNotFoundError(f"synthetic trace lacks its generation recipe: {recipe_path}")
    recipe = json.loads(recipe_path.read_text())
    measured = validate_oracle_file(path, count_unique=count_unique or "unique_objects" in recipe)
    logical_digest = measured["stream_sha256"]
    if logical_digest != recipe.get("sha256"):
        raise ValueError("stored synthetic stream differs from its accepted generation recipe")
    for field in ("record_count", "zero_size_count", "unique_objects"):
        if field in recipe and measured.get(field) != recipe[field]:
            raise ValueError(f"stored synthetic trace {field} differs from its generation recipe")
    result = dict(measured)
    result["stored_sha256"] = measured["sha256"]
    result["sha256"] = logical_digest
    result["storage_format"] = "zstd" if path.suffix == ".zst" else "raw"
    return result
