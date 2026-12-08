#!/usr/bin/env python3
"""Downloads of a package over two matched 30-day windows: before a tenure and at its end.

  oss_growth.py npm:@acme/sdk --from 2023-03-01 --to 2025-06-30
  oss_growth.py --ledger ledger.toml [--json]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass

USER_AGENT = "resume-skill-oss-growth/1"
PYPISTATS_DAYS = 180


@dataclass(frozen=True)
class Window:
    start: dt.date
    end: dt.date

    @classmethod
    def ending(cls, end: dt.date, days: int) -> Window:
        return cls(end - dt.timedelta(days=days - 1), end)


@dataclass
class Growth:
    registry: str
    package: str
    window_days: int
    baseline_end: str
    baseline: int | None
    latest_end: str
    latest: int
    multiple: float | None
    registry_multiple: float | None
    relative_multiple: float | None
    sources: list[str]
    note: str = ""


def fetch_json(url: str) -> object:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def npm_count(package: str | None, window: Window) -> tuple[int, str]:
    span = f"{window.start.isoformat()}:{window.end.isoformat()}"
    path = f"/downloads/point/{span}" + (f"/{urllib.parse.quote(package, safe='@')}" if package else "")
    url = "https://api.npmjs.org" + path
    data = fetch_json(url)
    if not isinstance(data, dict) or "downloads" not in data:
        raise LookupError(f"npm returned no downloads for {package or 'the registry'} in {span}: {data}")
    return int(data["downloads"]), url


def pypi_count(package: str, window: Window) -> tuple[int, str]:
    oldest = dt.date.today() - dt.timedelta(days=PYPISTATS_DAYS)
    if window.start < oldest:
        raise LookupError(
            f"pypistats keeps {PYPISTATS_DAYS} days; {window.start} is older. "
            "Query bigquery-public-data.pypi.file_downloads and record the count in the ledger.")
    url = f"https://pypistats.org/api/packages/{urllib.parse.quote(package.lower())}/overall?mirrors=false"
    data = fetch_json(url)
    rows = data.get("data", []) if isinstance(data, dict) else []
    total = sum(int(row["downloads"]) for row in rows
                if window.start.isoformat() <= row["date"] <= window.end.isoformat())
    return total, url


def ratio(new: int | None, old: int | None) -> float | None:
    return round(new / old, 2) if new is not None and old else None


def measure(registry: str, package: str, start: dt.date, end: dt.date, days: int) -> Growth:
    before, after = Window.ending(start, days), Window.ending(end, days)
    if registry == "npm":
        baseline, src_a = npm_count(package, before)
        latest, src_b = npm_count(package, after)
        reg_before, src_c = npm_count(None, before)
        reg_after, src_d = npm_count(None, after)
        sources, registry_multiple = [src_a, src_b, src_c, src_d], ratio(reg_after, reg_before)
    elif registry == "pypi":
        latest, src_b = pypi_count(package, after)
        try:
            baseline, src_a = pypi_count(package, before)
            sources = [src_a, src_b]
        except LookupError:
            baseline, sources = None, [src_b]
        registry_multiple = None
    else:
        raise ValueError(f"unsupported registry {registry!r}; use npm or pypi, or record the numbers in the ledger")

    note = ""
    if baseline is None:
        note = "baseline outside the registry's history; record it in the ledger by hand"
    elif baseline == 0:
        note = "no downloads before the tenure; report the latest count and the first publish date"
    multiple = ratio(latest, baseline)
    relative = round(multiple / registry_multiple, 2) if multiple and registry_multiple else None
    return Growth(registry, package, days, before.end.isoformat(), baseline, after.end.isoformat(), latest,
                  multiple, registry_multiple, relative, sources, note)


def human(n: int) -> str:
    for floor, size, suffix in ((1e9, 1e9, "B"), (1e6, 1e6, "M"), (1e4, 1e3, "K")):
        if n >= floor:
            return f"{n / size:.3g}{suffix}"
    return f"{n:,}"


def times(m: float) -> str:
    return f"{m:.0f}\u00d7" if m >= 100 else f"{m:.1f}\u00d7" if m >= 10 else f"{m:.2f}\u00d7"


def month(iso: str) -> str:
    return dt.date.fromisoformat(iso).strftime("%b %Y")


def cv_line(g: Growth) -> str:
    head = f"{g.package} {g.registry} downloads, {g.window_days} days:"
    if not g.baseline:
        return f"{head} {human(g.latest)} ({month(g.latest_end)})"
    return (f"{head} {human(g.baseline)} ({month(g.baseline_end)}) to {human(g.latest)} "
            f"({month(g.latest_end)}), {times(g.multiple)}")


def parse_spec(spec: str) -> tuple[str, str]:
    registry, sep, name = spec.partition(":")
    if not sep or not name:
        raise argparse.ArgumentTypeError(f"expected registry:name, got {spec!r}")
    return registry.lower(), name


def as_date(value: object) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("packages", nargs="*", type=parse_spec, help="registry:name, e.g. npm:@acme/sdk")
    parser.add_argument("--from", dest="start", help="tenure start, YYYY-MM-DD")
    parser.add_argument("--to", dest="end", help="tenure end, YYYY-MM-DD (default: yesterday)")
    parser.add_argument("--ledger", help="TOML ledger with [[package]] tables")
    parser.add_argument("--window", type=int, default=30, help="window length in days (default 30)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of CV lines")
    args = parser.parse_args(argv)

    yesterday = dt.date.today() - dt.timedelta(days=1)
    jobs: list[tuple[str, str, dt.date, dt.date]] = []
    if args.ledger:
        with open(args.ledger, "rb") as handle:
            for row in tomllib.load(handle).get("package", []):
                end = min(as_date(row["to"]), yesterday) if row.get("to") else yesterday
                jobs.append((row["registry"].lower(), row["name"], as_date(row["from"]), end))
    if args.packages:
        if not args.start:
            parser.error("--from is required with package arguments")
        end = min(dt.date.fromisoformat(args.end), yesterday) if args.end else yesterday
        jobs += [(reg, name, dt.date.fromisoformat(args.start), end) for reg, name in args.packages]
    if not jobs:
        parser.error("give registry:name arguments or --ledger")

    results, failed = [], 0
    for registry, name, start, end in jobs:
        try:
            results.append(measure(registry, name, start, end, args.window))
        except (LookupError, ValueError, urllib.error.URLError) as error:
            failed += 1
            print(f"{registry}:{name}: {error}", file=sys.stderr)

    if args.json:
        print(json.dumps([asdict(g) for g in results], indent=2))
    else:
        for g in results:
            print(cv_line(g))
            extra = [f"registry grew {times(g.registry_multiple)}, relative {times(g.relative_multiple)}"
                     if g.relative_multiple else "", g.note]
            for item in filter(None, extra):
                print(f"  {item}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
