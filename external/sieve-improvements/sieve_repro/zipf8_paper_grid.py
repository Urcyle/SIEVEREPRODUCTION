"""Recover Figure 8a's visible capacity grid from the supplied PDF vector paths."""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PAPER_PDF = ROOT / "paper_reference/supplied/Sieve is Simpler than LRU nsdi24-zhang-yazhuo.pdf"
AUDIT_PATH = ROOT / "paper_reference/figure8_capacity_grid_audit.json"
PAPER_CAPACITY_FRACTIONS = (0.001, 0.003, 0.01, 0.03, 0.1, 0.2, 0.4, 0.8)
LOCAL_ORIGINAL_SCALE_FRACTIONS = (0.001, 0.005, 0.01, 0.02, 0.05,
                                  0.1, 0.2, 0.4, 0.8)

# Figure 8a's PDF vector plot uses these horizontal positions for the labelled
# x-axis ticks 0% and 80%. The other three labels (20/40/60) fall on the same
# linear transform. Coordinates are PDF/Matplotlib path units, before transform.
X_AT_ZERO = 99.380624
X_AT_EIGHTY = 505.696577
AXIS_END_PERCENT = 80.0

SERIES_COLORS = {
    "LRU": "rgb(17.254639%, 62.744141%, 17.254639%)",
    "ARC": "rgb(0%, 0%, 50.195312%)",
    "LFU": "rgb(39.215088%, 58.430481%, 92.939758%)",
    "SIEVE": "rgb(100%, 54.901123%, 0%)",
}
FIGURE8A_TRANSFORM = "matrix(0.21616, 0, 0, -0.21616, 57.558, 149.222)"
XY_COMMAND = re.compile(r"(?:M|L)\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


def fractions_from_axis_positions(positions, *, x_at_zero=X_AT_ZERO,
                                  x_at_eighty=X_AT_EIGHTY):
    """Convert Figure 8a vector x coordinates to capacity fractions of WSS."""
    if (not positions or x_at_eighty <= x_at_zero or
            any(right <= left for left, right in zip(positions, positions[1:]))):
        raise ValueError("axis and marker positions must be ordered and nonempty")
    unrounded = tuple(((x - x_at_zero) / (x_at_eighty - x_at_zero)) *
                      AXIS_END_PERCENT / 100.0 for x in positions)
    if any(x <= 0 or x > 0.8001 for x in unrounded):
        raise ValueError("Figure 8a marker lies outside the labelled 0–80% axis")
    # The last marker and 80% tick differ by 0.008 PDF path units due to
    # independent vector rounding; clamp only that sub-0.002 percentage error.
    return tuple(round(min(x, 0.8), 9) for x in unrounded)


def missing_capacity_fractions(existing, paper=PAPER_CAPACITY_FRACTIONS):
    existing = tuple(existing)
    return tuple(fraction for fraction in paper
                 if not any(abs(fraction - value) < 1e-12 for value in existing))


def missing_run_keys(records, *, workload_label, trace_sha256, binary_sha256,
                     fractions=PAPER_CAPACITY_FRACTIONS,
                     policies=("lru", "lfu", "arc", "sieve")):
    """Return only paper-grid policy points without a matching successful run."""
    completed = set()
    for record in records:
        spec = record.get("spec", {})
        if (record.get("status") == "complete" and record.get("exit_code") == 0 and
                spec.get("workload_label") == workload_label and
                spec.get("trace_sha256") == trace_sha256 and
                spec.get("binary_sha256") == binary_sha256):
            completed.add((spec.get("capacity_fraction"), spec.get("policy")))
    return tuple((fraction, policy) for fraction in fractions for policy in policies
                 if (fraction, policy) not in completed)


def aggregate_seed_rows(rows, *, fractions=PAPER_CAPACITY_FRACTIONS,
                        policies=("lru", "lfu", "arc", "sieve")):
    """Aggregate three saved streams by exact integer counters, retaining range."""
    grouped = {}
    for row in rows:
        key = (row.get("capacity_fraction"), row.get("policy"))
        seed, requests, misses = row.get("seed"), row.get("requests"), row.get("misses")
        if (seed not in (42, 43, 44) or type(requests) is not int or requests <= 0 or
                type(misses) is not int or not 0 <= misses <= requests):
            raise ValueError("seed aggregation requires valid exact request/miss counters")
        grouped.setdefault(key, {})[seed] = row
    expected = {(fraction, policy) for fraction in fractions for policy in policies}
    if set(grouped) != expected or any(set(group) != {42, 43, 44} for group in grouped.values()):
        raise ValueError("seed aggregation requires exactly one row per seed/grid/policy point")
    output = []
    for fraction in fractions:
        for policy in policies:
            per_seed = grouped[(fraction, policy)]
            ratios = [per_seed[seed]["misses"] / per_seed[seed]["requests"]
                      for seed in (42, 43, 44)]
            misses = [per_seed[seed]["misses"] for seed in (42, 43, 44)]
            output.append({"capacity_fraction": fraction, "capacity_percent": 100 * fraction,
                           "policy": policy, "seed_count": 3,
                           "mean_miss_ratio": statistics.mean(ratios),
                           "minimum_miss_ratio": min(ratios), "maximum_miss_ratio": max(ratios),
                           "mean_misses": statistics.mean(misses),
                           "minimum_misses": min(misses), "maximum_misses": max(misses),
                           "misses_seed42": per_seed[42]["misses"],
                           "misses_seed43": per_seed[43]["misses"],
                           "misses_seed44": per_seed[44]["misses"]})
    return output


def _line_x_positions(path):
    points = XY_COMMAND.findall(path)
    return tuple(float(x) for x, _ in points)


def extract_series_positions(svg_path: Path):
    """Read each policy's eight vector x positions from the Figure 8a axes."""
    root = ET.parse(svg_path).getroot()
    found = {}
    for element in root.iter():
        if not element.tag.endswith("path"):
            continue
        if (element.attrib.get("fill") != "none" or
                element.attrib.get("transform") != FIGURE8A_TRANSFORM):
            continue
        color = element.attrib.get("stroke")
        policy = next((name for name, value in SERIES_COLORS.items()
                       if value == color), None)
        if policy is None:
            continue
        positions = _line_x_positions(element.attrib.get("d", ""))
        # Legend strokes have two points; the plotted policy lines have eight.
        if len(positions) != len(PAPER_CAPACITY_FRACTIONS):
            continue
        if policy in found:
            raise ValueError(f"multiple Figure 8a data lines found for {policy}")
        found[policy] = positions
    if set(found) != set(SERIES_COLORS):
        raise ValueError(f"incomplete Figure 8a vector series: {sorted(found)}")
    reference = found["LRU"]
    for policy, positions in found.items():
        if any(abs(left - right) > 0.02 for left, right in zip(reference, positions)):
            raise ValueError(f"{policy} marker positions differ from LRU's capacity grid")
    return found


def audit_pdf(pdf_path=PAPER_PDF):
    pdf_path = Path(pdf_path)
    with tempfile.TemporaryDirectory(prefix="sieve-figure8-svg-") as temp_dir:
        prefix = Path(temp_dir) / "page"
        subprocess.run(["pdftocairo", "-f", "10", "-l", "10", "-svg",
                        str(pdf_path), str(prefix)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        candidates = [prefix] if prefix.is_file() else sorted(Path(temp_dir).glob("page*.svg"))
        if len(candidates) != 1:
            raise ValueError(f"expected one rendered page 10 SVG, got {len(candidates)}")
        series = extract_series_positions(candidates[0])
    reference_positions = series["LRU"]
    fractions = fractions_from_axis_positions(reference_positions)
    for positions in series.values():
        derived = fractions_from_axis_positions(positions)
        if derived != fractions:
            raise ValueError("policy marker positions map to different capacity fractions")
    if any(abs(actual - expected) > 4e-5
           for actual, expected in zip(fractions, PAPER_CAPACITY_FRACTIONS)):
        raise ValueError(f"visible paper grid changed: {fractions}")
    return {
        "status": "passed_vector_marker_grid",
        "source_pdf": str(pdf_path.relative_to(ROOT) if pdf_path.is_relative_to(ROOT)
                           else pdf_path),
        "source_pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
        "pdf_page_number": 10,
        "printed_page_number": 1237,
        "panel": "Figure 8a",
        "axis": {"x_at_zero_percent": X_AT_ZERO,
                 "x_at_eighty_percent": X_AT_EIGHTY,
                 "labelled_ticks_percent": [0, 20, 40, 60, 80]},
        "vector_x_positions_by_policy": series,
        "vector_capacity_fraction_estimates": list(fractions),
        "capacity_fractions": list(PAPER_CAPACITY_FRACTIONS),
        "capacity_percent": [100 * fraction for fraction in PAPER_CAPACITY_FRACTIONS],
        "method": "Render PDF page 10 to SVG with pdftocairo; extract each colored Figure 8a line's eight M/L x coordinates from the shared axes transform; map linearly using the labelled 0% and 80% ticks. The mapped estimates align within 0.004 percentage points with the nominal grid. This recovers plotted marker locations, not underlying integer cache sizes or trace identity.",
        "limitations": [
            "The PDF does not identify the input seed or byte-identical random stream.",
            "The vector axes expose percentage positions, not exact integer capacities or realized WSS.",
            "The paper does not specify warm-up, object-size treatment, or exact averaging for this panel.",
        ],
    }


def write_audit(output=AUDIT_PATH):
    result = audit_pdf()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result
