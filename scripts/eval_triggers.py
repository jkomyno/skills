"""Trigger evals: does the corpus route each prompt to the skill that should answer it?

Cases are JSON lines under evals/triggers/. Ranking uses the same BM25 index
as 'route', so the run is deterministic and costs nothing. The 'eval' command
here also runs the case evals from eval_cases.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

import eval_cases
import index_skills
import route
import skilllib

TRIGGERS_DIR = "evals/triggers"
TRIGGER_KEYS = {"prompt", "router", "skill", "niche"}
LEAK_DEPTH = 50


@dataclass(frozen=True)
class TriggerCase:
    prompt: str
    router: str | None
    skill: str | None
    niche: bool
    source: str  # "evals/triggers/<file>:<line>"


@dataclass
class TriggerReport:
    cases: int
    router_cases: int
    router_hit1: float | None
    skill_cases: int
    skill_hit1: float | None
    skill_hit3: float | None
    per_skill: dict[str, dict]  # name -> {"tier", "cases", "hit1", "hit3"}
    failures: list[dict]  # {"source", "prompt", "kind", "expected", "got"}
    problems: list[str]
    passed: bool


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def _name(raw: dict, key: str) -> str | None:
    value = raw.get(key)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _parse_trigger(line: str, source: str) -> TriggerCase:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("each line must be a JSON object")
    unknown = sorted(set(raw) - TRIGGER_KEYS)
    if unknown:
        raise ValueError(f"unknown keys {unknown}")
    prompt = raw.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is required and must be a non-empty string")
    router, skill = _name(raw, "router"), _name(raw, "skill")
    if router is None and skill is None:
        raise ValueError("a case needs a router, a skill, or both")
    niche = raw.get("niche", False)
    if not isinstance(niche, bool):
        raise ValueError("niche must be true or false")
    return TriggerCase(prompt, router, skill, niche, source)


def load_trigger_cases(root: Path, overlays: Iterable[Path] = ()) -> tuple[list[TriggerCase], list[skilllib.Problem]]:
    """Read every evals/triggers/*.jsonl of the root and each overlay.

    Returns (cases, problems); a bad line yields a problem, not a case.
    """
    cases: list[TriggerCase] = []
    problems: list[skilllib.Problem] = []
    paths = [(base, p) for base in (root, *overlays) for p in sorted((base / TRIGGERS_DIR).glob("*.jsonl"))]
    for base, path in paths:
        rel = ("" if base == root else f"{base.name}:") + path.relative_to(base).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            source = f"{rel}:{number}"
            try:
                cases.append(_parse_trigger(line, source))
            except ValueError as exc:
                problems.append(skilllib.Problem("error", "eval", source, str(exc)))
    return cases, problems


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------


@dataclass
class _Tally:
    cases: int = 0
    hit1: int = 0
    hit3: int = 0

    def add(self, rank: int | None) -> None:
        """Record one case; rank is the 0-based position of the expected name in the top 3, or None."""
        self.cases += 1
        self.hit1 += rank == 0
        self.hit3 += rank is not None

    def rate1(self) -> float | None:
        return self.hit1 / self.cases if self.cases else None

    def rate3(self) -> float | None:
        return self.hit3 / self.cases if self.cases else None


class _Scorer:
    """Runs trigger cases against one index and accumulates tallies."""

    def __init__(self, corpus: skilllib.Corpus, conn: sqlite3.Connection):
        self.corpus = corpus
        self.conn = conn
        self.weights = corpus.config.get("route", "weights")
        self.per_skill = {skill.name: _Tally() for skill in corpus.skills}
        self.routers = _Tally()
        self.skills = _Tally()
        self.failures: list[dict] = []
        self.problems: list[str] = []

    def _problem(self, case: TriggerCase, message: str) -> None:
        self.problems.append(f"{case.source}: {message}")

    def _router(self, case: TriggerCase) -> skilllib.Skill | None:
        found = self.corpus.get(case.router) if case.router else None
        if case.router and (found is None or not found.is_router):
            self._problem(case, f"router {case.router!r} is not a router in skills/routers/")
            return None
        return found

    def _skill(self, case: TriggerCase) -> skilllib.Skill | None:
        if case.skill is None:
            return None
        found = self.corpus.get(case.skill)
        wanted = "niche" if case.niche else "atomic"
        if found is None:
            self._problem(case, f"skill {case.skill!r} does not exist")
        elif found.tier != wanted:
            hint = "; set niche=true" if found.is_niche else ""
            self._problem(case, f"skill {case.skill!r} is in {found.tier}/, but this case expects {wanted}/{hint}")
        else:
            return found
        return None

    def _miss(self, case: TriggerCase, kind: str, expected: str, hits: list[route.Hit]) -> None:
        self.failures.append({"source": case.source, "prompt": case.prompt, "kind": kind,
                              "expected": expected, "got": [hit.name for hit in hits]})

    def _score_router(self, case: TriggerCase, router: skilllib.Skill) -> None:
        hits = route.route(self.conn, case.prompt, k=3, routers_only=True, surface_only=True, weights=self.weights)
        rank = 0 if hits and hits[0].name == router.name else None
        self.routers.add(rank)
        self.per_skill[router.name].add(rank)
        if rank is None:
            self._miss(case, "router", router.name, hits)

    def _score_skill(self, case: TriggerCase, skill: skilllib.Skill) -> None:
        if case.niche:
            hits = route.route(self.conn, case.prompt, k=3, niche=True, weights=self.weights)
            leaked = route.route(self.conn, case.prompt, k=LEAK_DEPTH, weights=self.weights)
            if skill.name in [hit.name for hit in leaked]:
                self._problem(case, f"niche skill {skill.name!r} leaks into the general index")
        else:
            hits = route.route(self.conn, case.prompt, k=3, tier="atomic", weights=self.weights)
        names = [hit.name for hit in hits]
        rank = names.index(skill.name) if skill.name in names else None
        self.skills.add(rank)
        self.per_skill[skill.name].add(rank)
        if rank != 0:
            self._miss(case, "skill", skill.name, hits)

    def score(self, case: TriggerCase) -> None:
        router, skill = self._router(case), self._skill(case)
        if router is not None and skill is not None and skill.name not in router.routes:
            self._problem(case, f"routed: router {router.name!r} does not list {skill.name!r} in metadata.routes")
        if router is not None:
            self._score_router(case, router)
        if skill is not None:
            self._score_skill(case, skill)


def _bar_problems(config: skilllib.Config, scorer: _Scorer) -> list[str]:
    found = []
    minimum = config.get("evals", "min_cases_per_skill")
    for name, tally in scorer.per_skill.items():
        if tally.cases < minimum:
            found.append(f"{name} has {tally.cases} case(s); every skill needs at least {minimum}")
    measures = (
        ("router Hit@1", scorer.routers.rate1(), "router_hit1_min"),
        ("skill Hit@1", scorer.skills.rate1(), "skill_hit1_min"),
        ("skill Hit@3", scorer.skills.rate3(), "skill_hit3_min"),
    )
    for label, rate, key in measures:
        bar = config.get("evals", key)
        if rate is not None and rate < bar:
            found.append(f"{label} is {rate:.1%}, below the bar of {bar:.0%}")
    return found


def run_triggers(corpus: skilllib.Corpus, conn: sqlite3.Connection, cases: list[TriggerCase],
                 load_problems: Sequence[skilllib.Problem] = ()) -> TriggerReport:
    """Score trigger cases against the index. Returns the report; report.passed is True when no problem was found."""
    scorer = _Scorer(corpus, conn)
    for case in cases:
        scorer.score(case)
    problems = [str(p) for p in load_problems] + scorer.problems + _bar_problems(corpus.config, scorer)
    per_skill = {}
    for skill in corpus.skills:
        tally = scorer.per_skill[skill.name]
        per_skill[skill.name] = {"tier": skill.tier, "cases": tally.cases, "hit1": tally.rate1(),
                                 "hit3": None if skill.is_router else tally.rate3()}
    return TriggerReport(
        cases=len(cases),
        router_cases=scorer.routers.cases,
        router_hit1=scorer.routers.rate1(),
        skill_cases=scorer.skills.cases,
        skill_hit1=scorer.skills.rate1(),
        skill_hit3=scorer.skills.rate3(),
        per_skill=per_skill,
        failures=scorer.failures,
        problems=problems,
        passed=not problems,
    )


# --------------------------------------------------------------------------
# Command
# --------------------------------------------------------------------------


def _percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate:.1%}"


def _metrics_block(report: TriggerReport, config: skilllib.Config) -> list[str]:
    rows = (
        ("router Hit@1", report.router_hit1, report.router_cases, "router_hit1_min"),
        ("skill Hit@1", report.skill_hit1, report.skill_cases, "skill_hit1_min"),
        ("skill Hit@3", report.skill_hit3, report.skill_cases, "skill_hit3_min"),
    )
    return [f"{label:<13} {_percent(rate):>6}  n={n:<4} bar {config.get('evals', key):.0%}"
            for label, rate, n, key in rows]


def _skill_lines(report: TriggerReport, minimum: int, verbose: bool) -> list[str]:
    lines = []
    for name, entry in report.per_skill.items():
        weak = entry["cases"] < minimum or (entry["hit1"] is not None and entry["hit1"] < 1)
        if verbose or weak:
            lines.append(f"  {name:<28} {entry['tier']:<8} cases={entry['cases']:<3} "
                         f"hit@1={_percent(entry['hit1'])} hit@3={_percent(entry['hit3'])}")
    return lines


def _trigger_text(report: TriggerReport, config: skilllib.Config, verbose: bool) -> list[str]:
    lines = [f"trigger evals: {report.cases} cases", *_metrics_block(report, config)]
    if report.failures:
        lines += ["", f"misses ({len(report.failures)})"]
        for miss in report.failures:
            lines += [f"  {miss['source']}  {miss['prompt']!r}",
                      f"    expected {miss['expected']} ({miss['kind']}), got {', '.join(miss['got']) or 'nothing'}"]
    skill_lines = _skill_lines(report, config.get("evals", "min_cases_per_skill"), verbose)
    if skill_lines:
        lines += ["", "skills" if verbose else "skills below 100% Hit@1 or with too few cases", *skill_lines]
    return lines


def _case_text(results: list[eval_cases.CaseResult]) -> list[str]:
    lines = [f"case evals: {len(results)} cases"]
    for result in results:
        failed = [f"{c['check']}: {c['detail']}" for c in result.checks if c["status"] == "fail"]
        skipped = sum(c["status"] == "skip" for c in result.checks)
        note = f" ({skipped} transcript checks skipped)" if skipped else ""
        lines.append(f"  {'PASS' if result.passed else 'FAIL'}  {result.id}{note}")
        lines += [f"        {message}" for message in failed]
    return lines


def _load_failures(problems: list[skilllib.Problem]) -> list[eval_cases.CaseResult]:
    return [eval_cases.CaseResult(p.where, False, [{"check": "load", "status": "fail", "detail": p.message}])
            for p in problems]


def _save(root: Path, payload: dict) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = root / "data" / "runs" / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_from_args(args)
    conn = index_skills.open_index(corpus)
    report: TriggerReport | None = None
    results: list[eval_cases.CaseResult] = []
    if not args.cases_only:
        cases, load_problems = load_trigger_cases(corpus.root, corpus.overlays)
        report = run_triggers(corpus, conn, cases, load_problems)
    if not args.triggers_only:
        case_list, load_problems = eval_cases.load_cases(corpus.root, corpus.overlays)
        results = eval_cases.run_cases(corpus, conn, case_list, args.transcripts) + _load_failures(load_problems)
    passed = (report is None or report.passed) and all(r.passed for r in results)
    payload = {"fingerprint": skilllib.fingerprint(corpus.root, corpus.overlays),
               "triggers": asdict(report) if report else None,
               "cases": [asdict(r) for r in results],
               "passed": passed}
    counts = None
    if args.transcripts and not args.triggers_only:
        counts = {"pass": 0, "fail": 0, "skip": 0}
        for result in results:
            for check in result.transcript_checks:
                counts[check["status"]] += 1
        payload["transcripts"] = counts
    if args.save:
        print(_save(corpus.root, payload), file=sys.stderr)
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0 if passed else 1

    sections = []
    if report is not None:
        sections.append(_trigger_text(report, corpus.config, args.verbose))
    if not args.triggers_only:
        sections.append(_case_text(results))
    if counts is not None:
        sections.append([
            f"transcript checks: {counts['pass']} passed, {counts['fail']} failed, {counts['skip']} skipped",
        ])
    if report is not None and report.problems:
        sections.append(["problems", *[f"  {p}" for p in report.problems]])
    print("\n\n".join("\n".join(section) for section in sections))
    print("\n" + ("PASS" if passed else "FAIL"))
    return 0 if passed else 1


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "run trigger and case evals against the corpus"
    parser = sub.add_parser("eval", help=helptext, description=helptext)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--triggers-only", action="store_true", help="skip the case evals")
    scope.add_argument("--cases-only", action="store_true", help="skip the trigger evals")
    parser.add_argument("--transcripts", type=Path, metavar="DIR",
                        help="score <case id>.json recording fixtures or .txt/.md transcripts")
    parser.add_argument("--json", action="store_true", help="print one JSON object and nothing else")
    parser.add_argument("--save", action="store_true", help="also write the JSON under data/runs/")
    parser.add_argument("--verbose", action="store_true", help="list every skill, not only the weak ones")
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="eval"))
