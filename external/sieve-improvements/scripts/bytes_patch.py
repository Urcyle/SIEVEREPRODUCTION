#!/usr/bin/env python3
"""D2 (amendment 15, gap G1): a fingerprint table sized by an entry count, for runs where the cache is in bytes.

`ghost-fp=g` sizes the table floor(g * cache_size). With object sizes on, cache_size is bytes, so the table would hold
about mean-object-size times too many entries. `ghost-fp-n=N` sets the table to exactly N entries; N = 0 means no
table (plain SIEVE). Nothing else changes: same fingerprint, bucket, consume-on-hit and overwrite-on-evict rules.

Applied to a copy of the study tree (build/improve-src), never to the study tree itself:
  python3 -B scripts/bytes_patch.py build/improve-src build/improve-bytes-src

Checks before any D2 cell (tests/test_bytes_patch.py): with sizes ignored, ghost-fp-n=floor(0.25*C) reproduces the
study binary's ghost-fp=0.25 miss count exactly; ghost-fp-n=0 reproduces plain SIEVE exactly, sized and unsized.
"""
import shutil
import sys
from pathlib import Path

SIEVE = "libCacheSim/libCacheSim/cache/eviction/Sieve.c"
MARK = "ghost-fp-n"


def once(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"anchor {label!r} found {text.count(old)} times")
    return text.replace(old, new, 1)


def patch(text: str) -> str:
    if MARK in text:
        raise SystemExit("already patched")
    text = once(text, "static void Sieve_parse_improve(const char *params, double *fp_ratio, double *fp_lo, double *fp_hi,\n",
                "/* ghost-fp-n (scripts/bytes_patch.py): table entries given directly; -1 = not given. Reset by every init. */\n"
                "static int64_t fp_n_entries = -1;\n"
                "static void Sieve_parse_improve(const char *params, double *fp_ratio, double *fp_lo, double *fp_hi,\n",
                "static")
    text = once(text, "    if (strcasecmp(key, \"ghost-fp\") == 0) {\n      *fp_ratio = strtod(value, NULL);\n",
                "    if (strcasecmp(key, \"ghost-fp-n\") == 0) {\n"
                "      char *end = NULL;\n"
                "      long long n = strtoll(value, &end, 10);\n"
                "      if (value == NULL || *value == '\\0' || end == NULL || *end != '\\0' || n < 0) {\n"
                "        ERROR(\"Sieve ghost-fp-n must be a non-negative integer\\n\");\n"
                "        exit(1);\n"
                "      }\n"
                "      fp_n_entries = n;\n"
                "    } else if (strcasecmp(key, \"ghost-fp\") == 0) {\n      *fp_ratio = strtod(value, NULL);\n",
                "parse")
    text = once(text, "  /* ghost-adapt is meaningless without a table to size */\n",
                "  if (fp_n_entries >= 0 && (*fp_ratio > 0 || *fp_hi > 0)) {\n"
                "    ERROR(\"Sieve ghost-fp-n cannot be combined with ghost-fp or ghost-adapt\\n\");\n"
                "    exit(1);\n"
                "  }\n"
                "  /* ghost-adapt is meaningless without a table to size */\n", "exclusive")
    text = once(text, "    Sieve_parse_improve(cache_specific_params, &fp_ratio, &fp_lo, &fp_hi, &victim_k);\n  }\n",
                "    fp_n_entries = -1;\n"
                "    Sieve_parse_improve(cache_specific_params, &fp_ratio, &fp_lo, &fp_hi, &victim_k);\n  }\n"
                "  if (fp_n_entries > 0) {\n"
                "    fp_table_init(&params->fp, fp_n_entries);\n"
                "    params->fp_limit = params->fp.cap;\n"
                "  }\n", "init")
    text = once(text, "    } else if (strcasecmp(key, \"ghost-fp\") == 0 || strcasecmp(key, \"ghost-adapt\") == 0 ||\n",
                "    } else if (strcasecmp(key, \"ghost-fp\") == 0 || strcasecmp(key, \"ghost-adapt\") == 0 ||\n"
                "               strcasecmp(key, \"ghost-fp-n\") == 0 ||\n", "accept")
    return text


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if dst.exists():
        raise SystemExit(f"{dst} exists; refusing to overwrite")
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("_build", "build"))
    (dst / SIEVE).write_text(patch((dst / SIEVE).read_text()))
    print(f"patched {dst / SIEVE}")


if __name__ == "__main__":
    main()
