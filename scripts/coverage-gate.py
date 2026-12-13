#!/usr/bin/env python3
"""Coverage regression gate for the critical backend modules.

Reads a coverage.py JSON report (``pytest --cov --cov-branch --cov-report=json:FILE``) and
compares each module listed in the baseline with its recorded floor. Coverage combines
statements and branches, as coverage.py's own percentage does.

The baseline (backend/coverage-baseline.json) is a reviewed file: it only names critical
modules, so unrelated code never blocks. Raising a floor after adding tests is encouraged
(``--update`` rewrites the floors from the report); lowering one is a deliberate change that
shows up in review. Coverage is a regression control, not proof of correctness.

Usage: scripts/coverage-gate.py REPORT.json [--baseline FILE] [--update]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASELINE = ROOT / "backend" / "coverage-baseline.json"


def module_percentages(report: dict[str, Any], modules: list[str]) -> dict[str, float]:
    files: dict[str, Any] = report["files"]
    totals = {m: [0, 0] for m in modules}
    for path, data in files.items():
        for module in modules:
            if path.startswith(module.rstrip("/") + "/"):
                summary = data["summary"]
                totals[module][0] += summary["covered_lines"] + summary.get("covered_branches", 0)
                totals[module][1] += summary["num_statements"] + summary.get("num_branches", 0)
    missing = [m for m, (_, total) in totals.items() if total == 0]
    if missing:
        sys.exit(f"No measured code for: {', '.join(missing)} (wrong path or report?)")
    return {m: 100 * covered / total for m, (covered, total) in totals.items()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", type=Path)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--update", action="store_true", help="rewrite the floors from the report")
    args = parser.parse_args()

    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    floors: dict[str, float] = baseline["modules"]
    current = module_percentages(json.loads(args.report.read_text(encoding="utf-8")), list(floors))

    if args.update:
        baseline["modules"] = {m: math.floor(p * 10) / 10 for m, p in current.items()}
        args.baseline.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        print(f"Floors rewritten in {args.baseline}; review the change before committing.")
        return 0

    failed = False
    for module, floor in floors.items():
        value = current[module]
        status = "ok" if value >= floor else "BELOW BASELINE"
        failed |= value < floor
        print(f"{status:15} {module:40} {value:6.2f}%  (floor {floor:.1f}%)")
    if failed:
        print(
            "Coverage of a critical module fell below its baseline. Add tests, or lower the floor "
            "in backend/coverage-baseline.json as an explicit, reviewed change.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
