#!/usr/bin/env python3
"""Every number in a CV must come from the facts ledger, and none from a private row.

  pdftotext -layout cv.pdf - | claim_check.py ledger.toml -

A TOML ledger is read row by row, so numbers from rows with visibility = "private" are reported.
Any other ledger file is scanned as plain text. Exits 1 when a number is orphaned or private.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.#,])(?<!\+\+)(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d+))?"
    r"(?:\s?(?P<scale>[KMB])(?![A-Za-z]))?(?P<plus>\+)?")
SCALES = {"K": 1e3, "M": 1e6, "B": 1e9}
URL = re.compile(r"https?://\S+|\b[\w.-]+@[\w.-]+\.\w+|\b[\w-]+\.(?:dev|com|io|org|ai|net)(?:/\S*)?")
DATE = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:, \d{4})?\b"
                  r"|\b\d{4}-\d{2}-\d{2}\b")
VISIBILITIES = ("public", "ask", "private")


@dataclass(frozen=True)
class Num:
    text: str
    mantissa: float
    decimals: int
    scale: float
    plus: bool

    @property
    def value(self) -> float:
        return self.mantissa * self.scale

    def is_year(self) -> bool:
        return self.decimals == 0 and self.scale == 1 and not self.plus and 1950 <= self.mantissa <= 2099 \
            and "," not in self.text

    def matches(self, known: float) -> bool:
        if self.plus:
            return self.value <= known < self.value * 10
        return round(known / self.scale, self.decimals) == round(self.mantissa, self.decimals)


def numbers(text: str) -> list[Num]:
    found = []
    for m in NUMBER.finditer(DATE.sub(" ", URL.sub(" ", text))):
        frac = m.group("frac") or ""
        mantissa = float(m.group("int").replace(",", "") + (f".{frac}" if frac else ""))
        found.append(Num(m.group(0), mantissa, len(frac), SCALES.get(m.group("scale") or "", 1.0),
                         bool(m.group("plus"))))
    return found


def strings(node: object) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in strings(value)]
    if isinstance(node, list):
        return [s for value in node for s in strings(value)]
    return []


def ledger_values(path: Path) -> dict[str, list[float]]:
    """Known numbers grouped by the visibility of the row that states them."""
    by_vis: dict[str, list[float]] = {v: [] for v in VISIBILITIES}
    if path.suffix != ".toml":
        by_vis["public"] = [n.value for n in numbers(path.read_text(encoding="utf-8", errors="replace"))]
        return by_vis
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    for table in data.values():
        rows = table if isinstance(table, list) else [table]
        for row in rows:
            if not isinstance(row, dict):
                continue
            vis = row.get("visibility", "public")
            vis = vis if vis in VISIBILITIES else "ask"
            by_vis[vis] += [n.value for text in strings(row) for n in numbers(text)]
    return by_vis


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("cv", help="CV text (pdftotext output), or - for stdin")
    parser.add_argument("--years", action="store_true", help="check four-digit years too")
    args = parser.parse_args(argv)

    known = ledger_values(args.ledger)
    cv = sys.stdin.read() if args.cv == "-" else Path(args.cv).read_text(encoding="utf-8", errors="replace")
    if not cv.strip():
        parser.error("the CV text is empty; check the extraction command")
    report: dict[str, list[str]] = {"orphan": [], "private": [], "ask": []}
    checked = 0
    for lineno, line in enumerate(cv.splitlines(), 1):
        if re.fullmatch(r"\s*\d+\s*", line):
            continue
        for num in numbers(line):
            if num.is_year() and not args.years:
                continue
            checked += 1
            where = f"line {lineno}: {num.text!r} in {line.strip()[:90]!r}"
            if any(num.matches(v) for v in known["public"]):
                continue
            if any(num.matches(v) for v in known["ask"]):
                report["ask"].append(where)
            elif any(num.matches(v) for v in known["private"]):
                report["private"].append(where)
            else:
                report["orphan"].append(where)

    labels = {"orphan": "not in the ledger", "private": "only in private rows", "ask": "needs confirmation"}
    for kind, items in report.items():
        for item in items:
            print(f"{kind}: {item} ({labels[kind]})")
    print(f"checked {checked} numbers: {len(report['orphan'])} orphan, {len(report['private'])} private, "
          f"{len(report['ask'])} to confirm")
    return 1 if report["orphan"] or report["private"] else 0


if __name__ == "__main__":
    sys.exit(main())
