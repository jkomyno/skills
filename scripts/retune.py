"""Periodic pruning pass: read signals, propose changes, apply only the mechanical ones.

'retune' collects evidence from the overlap audit, the trigger evals, git
history, and optional usage and eval-run data. It proposes; it never edits
on its own. Cutting a skill and moving a tool-adjacent skill to niche/ are the
only changes it can apply, and only after confirmation. Everything else needs
judgment and is left to a human or an agent.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import attribution
import audit_overlap
import eval_cases
import eval_triggers
import index_skills
import ingest
import skilllib
from skilllib import ATTRIBUTION_FILE, SKILL_FILE, Corpus, Skill

KINDS = ("merge", "differentiate", "rewrite-description", "add-evals", "move-to-niche", "cut")
MECHANICAL = frozenset({"move-to-niche", "cut"})
USAGE_FILE = "data/usage.jsonl"
USAGE_MIN_DAYS = 30
RUNS_DIR = "data/runs"
TRIGGERS_GLOB = "evals/triggers/*.jsonl"
CASES_GLOB = "evals/cases/*.toml"
LOG_FILE = "retune/LOG.md"
TREND_METRICS = ("router_hit1", "skill_hit1", "skill_hit3")
APPLY_HINT = "python3 scripts/skills_cli.py retune --apply"

JUDGMENT = {
    "merge": "fold the shorter skill into the other by hand{cut}",
    "differentiate": "rewrite both descriptions so each names what the other does not cover, then run eval",
    "rewrite-description": "rewrite the description so the missed prompts rank this skill first, then run eval",
    "add-evals": "add trigger cases to evals/triggers/, phrased the way people talk, then run eval",
}


@dataclass(frozen=True)
class Proposal:
    id: str  # "<kind>:<target>", or "<kind>:<a>+<b>" for a pair (names sorted)
    kind: str  # one of KINDS
    targets: tuple[str, ...]
    rationale: str  # one or two plain sentences
    evidence: dict  # the numbers behind it, JSON-serialisable
    mechanical: bool  # True only for "cut" and "move-to-niche"
    case_counts: dict[str, int] = field(default_factory=dict)
    low_confidence: bool = False


# --------------------------------------------------------------------------
# Signals
# --------------------------------------------------------------------------


def _proposal(kind: str, targets: list[str] | tuple[str, ...], rationale: str, evidence: dict) -> Proposal:
    names = tuple(sorted(targets))
    return Proposal(f"{kind}:{'+'.join(names)}", kind, names, rationale, evidence, kind in MECHANICAL)


def _aware(moment: datetime.datetime) -> datetime.datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=datetime.UTC)


def git_last_touched(root: Path) -> Callable[[Skill], datetime.datetime | None]:
    """Return a lookup giving the commit date of a skill's last change, or None when git cannot say."""

    def lookup(skill: Skill) -> datetime.datetime | None:
        command = ["git", "log", "-1", "--format=%cI", "--", skill.rel]
        try:
            done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30)
            return datetime.datetime.fromisoformat(done.stdout.strip()) if done.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            return None

    return lookup


def _hit1_bar(corpus: Corpus, entry: dict) -> float:
    return corpus.config.get("evals", "router_hit1_min" if entry["tier"] == "routers" else "skill_hit1_min")


def _overlap(corpus: Corpus, report: eval_triggers.TriggerReport) -> list[Proposal]:
    rankings = Counter((f["expected"], f["got"][0]) for f in report.failures if f["got"])
    found = []
    for pair in audit_overlap.audit(corpus.skills, corpus.config):
        if not pair.flagged:
            continue
        rationale = pair.reason
        evidence = {"trigger": pair.trigger, "body": pair.body, "shared_terms": list(pair.shared_terms)}
        conflicts = []
        for expected, peer in ((pair.a, pair.b), (pair.b, pair.a)):
            entry = report.per_skill[expected]
            misses = rankings[expected, peer]
            if misses and entry["hit1"] < _hit1_bar(corpus, entry):
                conflicts.append({"expected": expected, "ranked_first": peer, "misses": misses, "hit1": entry["hit1"]})
                rationale += (f" {peer} ranked first in {misses} of {entry['cases']} trigger cases for {expected}, "
                              f"whose Hit@1 was {entry['hit1']:.0%}.")
        if conflicts:
            evidence["eval_conflicts"] = conflicts
        found.append(_proposal(pair.suggestion, [pair.a, pair.b], rationale, evidence))
    return found


def _weak(corpus: Corpus, report: eval_triggers.TriggerReport) -> list[Proposal]:
    config = corpus.config
    minimum = config.get("evals", "min_cases_per_skill")
    found = []
    for name, entry in report.per_skill.items():
        if entry["cases"] < minimum:
            found.append(_proposal(
                "add-evals", [name],
                f"{name} has {entry['cases']} trigger case(s); every skill needs at least {minimum}.",
                {"cases": entry["cases"], "min_cases": minimum}))
        bar = _hit1_bar(corpus, entry)
        if entry["hit1"] is not None and entry["hit1"] < bar:
            missed = [{"prompt": f["prompt"], "ranked_instead": f["got"]}
                      for f in report.failures if f["expected"] == name]
            found.append(_proposal(
                "rewrite-description", [name],
                f"{name} ranks first for {entry['hit1']:.0%} of its {entry['cases']} eval prompts. The bar is "
                f"{bar:.0%}. Review the missed prompts before changing its description.",
                {"cases": entry["cases"], "hit1": entry["hit1"], "hit3": entry["hit3"], "missed": missed}))
    return found


def _stale(corpus: Corpus, now: datetime.datetime, last_touched: Callable[[Skill], datetime.datetime | None]
           ) -> list[Proposal]:
    limit = corpus.config.get("retune", "stale_days")
    found = []
    for skill in corpus.skills:
        touched = None if skill.is_router else last_touched(skill)
        if touched is None:
            continue
        days = (now - _aware(touched)).days
        if days > limit:
            found.append(_proposal(
                "cut", [skill.name],
                f"{skill.name} was untouched for {days} days: confirm it is still right, or cut it.",
                {"last_touched": touched.date().isoformat(), "days": days}))
    return found


def _read_usage(path: Path) -> tuple[list[tuple[str, datetime.datetime]], int]:
    records, malformed = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            records.append((raw["skill"], _aware(datetime.datetime.fromisoformat(raw["ts"]))))
        except (ValueError, KeyError, TypeError):
            malformed += 1
    return records, malformed


def _usage(corpus: Corpus) -> tuple[list[Proposal], list[str]]:
    path = corpus.root / USAGE_FILE
    if not path.is_file():
        return [], [f"no usage data ({USAGE_FILE}); usage-based proposals skipped"]
    records, malformed = _read_usage(path)
    notes = [f"{malformed} malformed line(s) skipped in {USAGE_FILE}"] if malformed else []
    stamps = [ts for _, ts in records]
    span = (max(stamps) - min(stamps)).days if stamps else 0
    if span < USAGE_MIN_DAYS:
        return [], [*notes, f"usage data spans {span} day(s); usage-based proposals need at least {USAGE_MIN_DAYS}"]
    seen = {name for name, _ in records}
    unused = [s for s in corpus.skills if not s.is_router and s.name not in seen]
    return [
        _proposal("cut", [s.name], f"{s.name} was never used in the {span}-day window recorded in {USAGE_FILE}.",
                  {"usage_records": 0, "usage_window_days": span})
        for s in unused
    ], notes


def _leaks(corpus: Corpus) -> list[Proposal]:
    messages: dict[str, list[str]] = {}
    for problem in skilllib.validate(corpus):
        skill = corpus.get(Path(problem.where).name) if problem.code == "niche-leak" else None
        if skill is not None and not skill.is_router:
            messages.setdefault(skill.name, []).append(problem.message)
    return [
        _proposal("move-to-niche", [name], f"{name} is tool-adjacent and belongs in skills/niche/: {found[0]}",
                  {"lint": found})
        for name, found in messages.items()
    ]


def _trend(root: Path, report: eval_triggers.TriggerReport) -> tuple[dict | None, list[str]]:
    runs = sorted((root / RUNS_DIR).glob("*.json"))
    skipped = ["no saved eval run (eval --save); trend skipped"]
    if not runs:
        return None, skipped
    try:
        saved = json.loads(runs[-1].read_text(encoding="utf-8"))["triggers"]
    except (OSError, ValueError, KeyError, TypeError):
        saved = None
    if not isinstance(saved, dict):
        return None, [f"{RUNS_DIR}/{runs[-1].name} has no trigger results; trend skipped"]
    trend: dict = {"run": runs[-1].name}
    for metric in TREND_METRICS:
        before, now = saved.get(metric), getattr(report, metric)
        delta = round(now - before, 4) if before is not None and now is not None else None
        trend[metric] = {"previous": before, "current": now, "delta": delta}
    return trend, []


def _combine(found: list[Proposal]) -> list[Proposal]:
    """Merge proposals that share an id into one carrying every piece of evidence."""
    by_id: dict[str, Proposal] = {}
    for proposal in found:
        known = by_id.get(proposal.id)
        if known is not None:
            proposal = replace(known, rationale=f"{known.rationale} {proposal.rationale}",
                               evidence={**known.evidence, **proposal.evidence})
        by_id[proposal.id] = proposal
    return list(by_id.values())


def _with_coverage(proposal: Proposal, counts: dict[str, int], minimum: int) -> Proposal:
    case_counts = {name: counts[name] for name in proposal.targets}
    return replace(proposal, case_counts=case_counts, low_confidence=any(n < minimum for n in case_counts.values()))


def _order(proposal: Proposal) -> tuple[bool, bool, bool, int, str]:
    return (proposal.mechanical, proposal.low_confidence, "eval_conflicts" not in proposal.evidence,
            KINDS.index(proposal.kind), proposal.id)


def _recorded_cases(corpus: Corpus, conn, transcripts: Path) -> tuple[dict, list[str]]:
    cases, problems = eval_cases.load_cases(corpus.root)
    counts = {"pass": 0, "fail": 0, "skip": 0}
    by_skill: dict[str, dict[str, int]] = {}
    failures = []
    for case, result in zip(cases, eval_cases.run_cases(corpus, conn, cases, transcripts), strict=True):
        checks = result.transcript_checks
        if not checks:
            continue
        failed = [check for check in checks if check["status"] == "fail"]
        if failed:
            status = "fail"
        else:
            status = "pass" if any(check["status"] == "pass" for check in checks) else "skip"
        counts[status] += 1
        if skill := case.skill or case.router:
            by_skill.setdefault(skill, dict.fromkeys(counts, 0))[status] += 1
        failures.extend({"case": case.id, "check": check["check"], "detail": check["detail"]} for check in failed)
    return {"cases": counts, "by_skill": by_skill, "failures": failures}, [str(problem) for problem in problems]


def collect(corpus: Corpus, *, now: datetime.datetime | None = None,
            last_touched: Callable[[Skill], datetime.datetime | None] | None = None,
            transcripts: Path | None = None) -> dict:
    """Gather every signal. Returns {"proposals": list[Proposal], "signals": dict, "notes": list[str]}.

    now and last_touched default to the current time and to git history; pass them to test or replay.
    """
    minimum = corpus.config.get("retune", "min_cases")
    if type(minimum) is not int or minimum < 1:
        raise SystemExit("retune.min_cases must be a positive integer")
    now = _aware(now or datetime.datetime.now(datetime.UTC))
    cases, load_problems = eval_triggers.load_trigger_cases(corpus.root)
    conn = index_skills.build_memory(corpus)
    report = eval_triggers.run_triggers(corpus, conn, cases, load_problems)
    overlap, weak = _overlap(corpus, report), _weak(corpus, report)
    stale = _stale(corpus, now, last_touched or git_last_touched(corpus.root))
    unused, notes = _usage(corpus)
    leaks = _leaks(corpus)
    trend, trend_notes = _trend(corpus.root, report)
    counts = {name: entry["cases"] for name, entry in report.per_skill.items()}
    signals: dict = {
        "skills_by_tier": {tier: len(corpus.by_tier(tier)) for tier in skilllib.TIERS},
        "flagged_pairs": len(overlap),
        "weak_skills": len({p.targets[0] for p in weak}),
        "insufficient_eval_coverage": {
            "min_cases": minimum,
            "skills": {name: count for name, count in sorted(counts.items()) if count < minimum},
        },
        "stale_skills": len(stale),
        "leaks": len(leaks),
    }
    if trend:
        signals["trend"] = trend
    if transcripts is not None:
        signals["transcripts"], replay_notes = _recorded_cases(corpus, conn, transcripts)
        notes.extend(replay_notes)
    combined = _combine([*overlap, *weak, *stale, *unused, *leaks])
    proposals = sorted((_with_coverage(p, counts, minimum) for p in combined), key=_order)
    return {"proposals": proposals, "signals": signals, "notes": [*notes, *trend_notes]}


# --------------------------------------------------------------------------
# Applying
# --------------------------------------------------------------------------


@dataclass
class _Plan:
    remove: list[Path] = field(default_factory=list)  # directories and files to delete
    move: tuple[Path, Path] | None = None
    writes: dict[Path, str] = field(default_factory=dict)  # file -> new text
    details: list[str] = field(default_factory=list)  # removed router lines and warnings

    def actions(self, root: Path) -> list[str]:
        def rel(path: Path) -> str:
            return path.relative_to(root).as_posix()

        found = [f"move {rel(self.move[0])}/ -> {rel(self.move[1])}/"] if self.move else []
        found += [f"delete {rel(path)}{'/' if path.is_dir() else ''}" for path in self.remove]
        return found + [f"edit {rel(path)}" for path in self.writes]


def _mentions(line: str, name: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", line) is not None


def _is_entry(line: str) -> bool:
    return bool(re.match(r"\s*(\||[-*+] |\d+[.)] )", line))


def _strip_route(router: Skill, name: str, root: Path) -> tuple[str, list[str]]:
    """Return the router text without the route, and the lines removed or flagged."""
    lines = (router.path / SKILL_FILE).read_text(encoding="utf-8").split("\n")
    close = next(i for i in range(1, len(lines)) if lines[i].rstrip() == "---")
    where, details, kept = (router.path / SKILL_FILE).relative_to(root).as_posix(), [], []
    remaining = [route for route in router.routes if route != name]
    for index, line in enumerate(lines):
        number = index + 1
        if 0 < index < close and re.match(r"\s*routes:", line):
            indent = line[: len(line) - len(line.lstrip())]
            line = f"{indent}routes: {', '.join(remaining) if remaining else chr(34) * 2}"
            if not remaining:
                details.append(f"warning: {where} would route to nothing; give it routes or delete it")
        elif index > close and _mentions(line, name):
            if f"{chr(96)}{name}{chr(96)}" in line and _is_entry(line):
                details.append(f"remove {where}:{number}: {line.strip()}")
                continue
            details.append(f"warning: {where}:{number} still mentions {name}: {line.strip()}")
        kept.append(line)
    return "\n".join(kept), details


def _edit_triggers(root: Path, name: str, kind: str) -> dict[Path, str]:
    """Rewrite trigger files: drop the skill's cases for a cut, mark them niche for a move."""
    edits = {}
    for path in sorted(root.glob(TRIGGERS_GLOB)):
        original = path.read_text(encoding="utf-8")
        kept = []
        for line in original.splitlines(keepends=True):
            try:
                case = json.loads(line)
            except ValueError:
                case = None
            if not (isinstance(case, dict) and case.get("skill") == name):
                kept.append(line)
            elif kind == "move-to-niche":
                niche = {"prompt": case.get("prompt"), "skill": name, "niche": True}
                kept.append(json.dumps(niche, ensure_ascii=False, separators=(",", ":")) + "\n")
        if "".join(kept) != original:
            edits[path] = "".join(kept)
    return edits


def _case_files(root: Path, name: str) -> list[Path]:
    found = []
    for path in sorted(root.glob(CASES_GLOB)):
        try:
            case = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        loads = case.get("transcript_must_load")
        if case.get("skill") == name or (isinstance(loads, list) and name in loads):
            found.append(path)
    return found


def _add_requires_cli(text: str, cli: str) -> str:
    """Insert 'requires-cli' under metadata in the frontmatter text, leaving every other line alone."""
    lines = text.split("\n")
    close = next(i for i in range(1, len(lines)) if lines[i].rstrip() == "---")
    start = next((i for i in range(1, close) if lines[i].rstrip() == "metadata:"), None)
    if start is None:
        lines[close:close] = ["metadata:", f"  requires-cli: {cli}"]
        return "\n".join(lines)
    end = start + 1
    while end < close and lines[end].startswith(" "):
        end += 1
    first = lines[start + 1] if start + 1 < end else "  "
    lines.insert(end, f"{first[: len(first) - len(first.lstrip())]}requires-cli: {cli}")
    return "\n".join(lines)


def _plan(corpus: Corpus, kind: str, skill: Skill) -> _Plan:
    root, plan = corpus.root, _Plan()
    for router in (corpus.get(name) for name in corpus.routers_of(skill.name)):
        plan.writes[router.path / SKILL_FILE], found = _strip_route(router, skill.name, root)
        plan.details += found
    plan.writes.update(_edit_triggers(root, skill.name, kind))
    cases = _case_files(root, skill.name)
    if kind == "cut":
        plan.remove += [skill.path, *cases]
    else:
        dest = root / "skills" / "niche" / skill.name
        plan.move = (skill.path, dest)
        if not skill.requires_cli:
            text = (skill.path / SKILL_FILE).read_text(encoding="utf-8")
            plan.writes[dest / SKILL_FILE] = _add_requires_cli(text, skill.name.split("-")[0])
        plan.details += [f"warning: {path.relative_to(root).as_posix()} names {skill.name}; "
                         "check it still passes now that the skill is not routed" for path in cases]
    if skill.origin == "adapted":
        index = root / ATTRIBUTION_FILE
        remaining = [item for item in corpus.skills if item.name != skill.name]
        if plan.move:
            # Render the new path using the attribution files that the move will carry.
            remaining.append(replace(skill, rel=plan.move[1].relative_to(root).as_posix()))
        planned = replace(corpus, skills=remaining)
        plan.writes[index] = attribution.with_index(planned, index.read_text(encoding="utf-8"))

    return plan


def _execute(plan: _Plan) -> None:
    if plan.move:
        plan.move[1].parent.mkdir(parents=True, exist_ok=True)
        shutil.move(plan.move[0], plan.move[1])
    for path in plan.remove:
        shutil.rmtree(path) if path.is_dir() else path.unlink()
    for path, text in plan.writes.items():
        path.write_text(text, encoding="utf-8")


def _log(root: Path, proposal: Proposal, today: datetime.date, actions: list[str]) -> None:
    path = root / LOG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.is_file() else "# Retune log\n"
    evidence = json.dumps(proposal.evidence, ensure_ascii=False, separators=(",", ":"))
    fence = chr(96) * 3
    entry = (f"\n## {today.isoformat()} {proposal.id}\n\n{proposal.rationale}\n\n{fence}json\n{evidence}\n{fence}\n\n"
             "Paths changed:\n" + "\n".join(f"- {action}" for action in actions) + "\n")
    path.write_text(existing.rstrip("\n") + "\n" + entry, encoding="utf-8")


def _judgment(corpus: Corpus, proposal: Proposal) -> str:
    cut = ""
    if proposal.kind == "merge":
        movable = [s for s in (corpus.get(name) for name in proposal.targets) if s and not s.is_router]
        if movable:
            shortest = min(movable, key=lambda s: s.body.strip().count("\n"))
            cut = f", then cut it with retune --apply cut:{shortest.name}"
    return JUDGMENT[proposal.kind].format(cut=cut)


def _refusal(corpus: Corpus, proposal: Proposal, skill: Skill | None) -> str:
    """Return why a mechanical proposal cannot be applied, or an empty string."""
    if skill is None:
        return f"{proposal.targets[0]} no longer exists"
    if skill.is_router:
        return f"{skill.name} is a router; routers are never cut or moved"
    if proposal.kind == "move-to-niche" and skill.is_niche:
        return f"{skill.name} is already in niche/"
    if proposal.kind == "move-to-niche" and (corpus.root / "skills" / "niche" / skill.name).exists():
        return f"skills/niche/{skill.name} already exists"
    return ""


def apply(corpus: Corpus, proposal: Proposal, *, yes: bool = False, today: datetime.date | None = None) -> int:
    """Apply a mechanical proposal after confirmation. Returns a process exit code.

    The full plan is printed before anything changes. Without yes and a terminal,
    nothing changes and the result is 1.
    """
    if not proposal.mechanical:
        print(f"{proposal.id} is not mechanical: it needs judgment. To resolve it, {_judgment(corpus, proposal)}.")
        return 1
    skill = corpus.get(proposal.targets[0])
    refusal = _refusal(corpus, proposal, skill)
    if refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    try:
        plan = _plan(corpus, proposal.kind, skill)
    except (OSError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    actions = plan.actions(corpus.root)
    print(f"plan for {proposal.id}:")
    if proposal.low_confidence:
        print(f"  {_confidence_line(proposal)}")
    print("\n".join(f"  {line}" for line in [*actions, *plan.details]))
    if not ingest.confirm(f"Apply {proposal.id}?", yes):
        return 1
    _execute(plan)
    _log(corpus.root, proposal, today or datetime.date.today(), actions)
    print(f"applied {proposal.id}; logged in {LOG_FILE}")
    remaining = skilllib.errors(skilllib.validate(skilllib.load_corpus(corpus.root, corpus.overlays)))
    if remaining:
        print(skilllib.format_problems(remaining))
        print("fix these before committing")
    print("next: run 'python3 scripts/skills_cli.py eval' before committing")
    return 0


# --------------------------------------------------------------------------
# Command
# --------------------------------------------------------------------------


def _percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _trend_lines(trend: dict) -> list[str]:
    lines = [f"  trend against saved run {trend['run']}"]
    for metric in TREND_METRICS:
        entry = trend[metric]
        delta = "n/a" if entry["delta"] is None else f"{entry['delta']:+.1%}"
        lines.append(f"    {metric:<12} {_percent(entry['previous']):>6} -> {_percent(entry['current']):>6} ({delta})")
    return lines


def _confidence_line(proposal: Proposal) -> str:
    counts = ", ".join(f"{name} n={count}" for name, count in proposal.case_counts.items())
    return f"low-confidence trigger evidence ({counts})"


def _recorded_lines(recorded: dict) -> list[str]:
    counts = recorded["cases"]
    lines = [f"  transcript cases: {counts['pass']} passed, {counts['fail']} failed, {counts['skip']} skipped"]
    for name, summary in sorted(recorded["by_skill"].items()):
        lines.append(f"    {name}: {summary['pass']} passed, {summary['fail']} failed, {summary['skip']} skipped")
    lines.extend(f"    {failure['case']} {failure['check']}: {failure['detail']}" for failure in recorded["failures"])
    return lines


def format_report(result: dict) -> str:
    """Render collect() output as the human report."""
    signals, proposals = result["signals"], result["proposals"]
    tiers = signals["skills_by_tier"]
    coverage = signals["insufficient_eval_coverage"]
    lines = [
        "signals",
        f"  skills: {tiers['routers']} routers, {tiers['atomic']} atomic, {tiers['niche']} niche",
        f"  flagged overlap pairs: {signals['flagged_pairs']}",
        f"  skills with weak or missing evals: {signals['weak_skills']}",
        f"  insufficient eval coverage: {len(coverage['skills'])} skill(s) below {coverage['min_cases']} trigger cases",
        *(f"    {name}: {count}" for name, count in coverage["skills"].items()),
        f"  stale skills: {signals['stale_skills']}",
        f"  niche leaks: {signals['leaks']}",
    ]
    if "trend" in signals:
        lines += _trend_lines(signals["trend"])
    if "transcripts" in signals:
        lines += _recorded_lines(signals["transcripts"])
    if result["notes"]:
        lines += ["", "notes", *[f"  {note}" for note in result["notes"]]]
    for number, proposal in enumerate(proposals, 1):
        lines += ["", f"{number}. {proposal.id}  [{proposal.kind}]", f"   targets: {', '.join(proposal.targets)}",
                  f"   {proposal.rationale}"]
        if proposal.low_confidence:
            lines.append(f"   {_confidence_line(proposal)}")
        lines.append(f"   apply with: {APPLY_HINT} {proposal.id}" if proposal.mechanical else "   needs judgment")
    mechanical = sum(p.mechanical for p in proposals)
    lines += ["", f"{len(proposals)} proposals: {mechanical} mechanical, {len(proposals) - mechanical} need judgment"]
    return "\n".join(lines)


def _find(corpus: Corpus, proposals: list[Proposal], proposal_id: str) -> Proposal | None:
    """Look up a proposal; 'cut:<skill>' also works for any skill, so a merge can finish by hand."""
    found = next((p for p in proposals if p.id == proposal_id), None)
    name = proposal_id.removeprefix("cut:")
    if found is None and proposal_id.startswith("cut:") and corpus.get(name):
        return _proposal("cut", [name], f"{name} was cut by request, for example after merging it into another skill.",
                         {"requested": True})
    return found


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_from_args(args)
    for key in ("stale_days", "min_cases"):
        value = getattr(args, key)
        if value is not None:
            corpus.config.data["retune"] = {**corpus.config.section("retune"), key: value}
    result = collect(corpus, transcripts=args.transcripts)
    if args.apply:
        proposal = _find(corpus, result["proposals"], args.apply)
        if proposal is None:
            valid = ", ".join(p.id for p in result["proposals"]) or "none"
            print(f"unknown proposal id {args.apply!r}; valid ids: {valid}", file=sys.stderr)
            return 1
        return apply(corpus, proposal, yes=args.yes)
    if args.json:
        payload = {"signals": result["signals"], "notes": result["notes"],
                   "proposals": [asdict(p) for p in result["proposals"]]}
        print(json.dumps(payload, indent=2))
    else:
        print(format_report(result))
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "propose corpus pruning from overlap, evals, age, and usage; apply cuts and niche moves on request"
    parser = sub.add_parser("retune", help=helptext, description=helptext)
    parser.add_argument("--json", action="store_true", help="print signals, notes, and proposals as JSON")
    parser.add_argument("--apply", metavar="ID", help="apply one mechanical proposal, for example cut:old-skill")
    parser.add_argument("--yes", action="store_true", help="with --apply: do not ask for confirmation")
    parser.add_argument("--stale-days", type=int, metavar="N", help="override retune.stale_days from skills.toml")
    parser.add_argument("--min-cases", type=int, metavar="N", help="override retune.min_cases from skills.toml")
    parser.add_argument("--transcripts", type=Path, metavar="DIR", help="report recorded case outcomes")
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="retune"))
