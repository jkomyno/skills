"""Case evals: follow one prompt end to end and grade what a harness would load.

Each case is a TOML file under evals/cases/. Routing and composed-context
checks need no model. Behavior checks run only against a recorded transcript.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import route
import skilllib

CASES_DIR = "evals/cases"
CASE_KEYS = {
    "id", "prompt", "harness", "router", "skill",
    "context_must_contain", "context_must_not_contain", "transcript_must_load", "behaviors",
}
BEHAVIOR_KEYS = {"id", "description", "must_match", "must_not_match", "source"}
TRANSCRIPT_SUFFIXES = (".json", ".txt", ".md")


@dataclass(frozen=True)
class Behavior:
    id: str
    description: str
    must_match: str | None
    must_not_match: str | None
    source: str | None = None


@dataclass(frozen=True)
class Case:
    id: str
    prompt: str
    harness: str | None
    router: str | None
    skill: str | None
    context_must_contain: tuple[str, ...]
    context_must_not_contain: tuple[str, ...]
    behaviors: tuple[Behavior, ...]
    source: str
    transcript_must_load: tuple[str, ...] = ()


@dataclass
class CaseResult:
    id: str
    passed: bool
    checks: list[dict]  # each {"check": str, "status": "pass" | "fail" | "skip", "detail": str}

    @property
    def transcript_checks(self) -> list[dict]:
        return [check for check in self.checks if check["check"].startswith(("behavior:", "transcript:"))]


@dataclass(frozen=True)
class Transcript:
    plain_text: str | None = None
    loaded: tuple[str, ...] = ()
    evidence: tuple[tuple[str, str], ...] = ()

    def text(self, source: str | None) -> str | None:
        if self.plain_text is not None:
            return self.plain_text if source is None else None
        return "\n".join(text for kind, text in self.evidence if source is None or source == kind)


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def _text(raw: dict, key: str, *, required: bool = False, where: str = "") -> str | None:
    value = raw.get(key)
    if value is None:
        if required:
            raise ValueError(f"{where}{key} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}{key} must be a non-empty string")
    return value


def _strings(raw: dict, key: str) -> tuple[str, ...]:
    value = raw.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        raise ValueError(f"{key} must be a list of non-empty strings")
    return tuple(value)


def _pattern(raw: dict, key: str, where: str) -> str | None:
    value = raw.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{where}{key} must be a string")
    try:
        re.compile(value)
    except re.error as exc:
        raise ValueError(f"{where}{key} is not a valid regular expression: {exc}") from exc
    return value


def _parse_behavior(raw: object, index: int) -> Behavior:
    where = f"behaviors[{index}]."
    if not isinstance(raw, dict):
        raise ValueError(f"behaviors[{index}] must be a table")
    unknown = sorted(set(raw) - BEHAVIOR_KEYS)
    if unknown:
        raise ValueError(f"{where} unknown keys {unknown}")
    behavior = Behavior(
        id=_text(raw, "id", required=True, where=where),
        description=_text(raw, "description", where=where) or "",
        must_match=_pattern(raw, "must_match", where),
        must_not_match=_pattern(raw, "must_not_match", where),
        source=_text(raw, "source", where=where),
    )
    if behavior.must_match is None and behavior.must_not_match is None:
        raise ValueError(f"behavior {behavior.id!r} needs must_match or must_not_match")
    if behavior.source not in (None, "assistant", "tool_call"):
        raise ValueError(f"{where}source must be 'assistant' or 'tool_call'")
    return behavior


def _parse_case(raw: dict, source: str) -> Case:
    unknown = sorted(set(raw) - CASE_KEYS)
    if unknown:
        raise ValueError(f"unknown keys {unknown}")
    behaviors = raw.get("behaviors", [])
    if not isinstance(behaviors, list):
        raise ValueError("behaviors must be an array of tables")
    parsed = tuple(_parse_behavior(item, i) for i, item in enumerate(behaviors))
    ids = [b.id for b in parsed]
    if len(set(ids)) != len(ids):
        raise ValueError("behavior ids must be unique within a case")
    case_id = _text(raw, "id", required=True)
    if Path(case_id).name != case_id or case_id in (".", ".."):
        raise ValueError("id must be a filename component")
    return Case(
        id=case_id,
        prompt=_text(raw, "prompt", required=True),
        harness=_text(raw, "harness"),
        router=_text(raw, "router"),
        skill=_text(raw, "skill"),
        context_must_contain=_strings(raw, "context_must_contain"),
        context_must_not_contain=_strings(raw, "context_must_not_contain"),
        behaviors=parsed,
        source=source,
        transcript_must_load=_strings(raw, "transcript_must_load"),
    )


def load_cases(root: Path, overlays: Iterable[Path] = ()) -> tuple[list[Case], list[skilllib.Problem]]:
    """Read every evals/cases/*.toml of the root and each overlay.

    Returns (cases, problems); a bad file yields a problem, not a case.
    """
    cases: list[Case] = []
    problems: list[skilllib.Problem] = []
    seen: dict[str, str] = {}
    paths = [(base, p) for base in (root, *overlays) for p in sorted((base / CASES_DIR).glob("*.toml"))]
    for base, path in paths:
        source = ("" if base == root else f"{base.name}:") + path.relative_to(base).as_posix()
        try:
            case = _parse_case(tomllib.loads(path.read_text(encoding="utf-8")), source)
            if case.id in seen:
                raise ValueError(f"duplicate case id {case.id!r}, already used by {seen[case.id]}")
        except (ValueError, UnicodeDecodeError) as exc:  # TOMLDecodeError is a ValueError
            problems.append(skilllib.Problem("error", "eval", source, str(exc)))
            continue
        seen[case.id] = source
        cases.append(case)
    return cases, problems


# --------------------------------------------------------------------------
# Grading
# --------------------------------------------------------------------------


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"check": name, "status": "pass" if ok else "fail", "detail": detail}


def _names(hits: list[route.Hit]) -> str:
    return ", ".join(hit.name for hit in hits) or "nothing"


def _router_check(corpus: skilllib.Corpus, conn, case: Case) -> dict:
    hits = route.route(conn, case.prompt, k=3, routers_only=True, surface_only=True,
                       weights=corpus.config.get("route", "weights"))
    return _check("router", bool(hits) and hits[0].name == case.router,
                  f"expected {case.router} first, got {_names(hits)}")


def _skill_check(corpus: skilllib.Corpus, conn, case: Case, skill: skilllib.Skill,
                 router: skilllib.Skill | None, harness: str | None) -> dict:
    weights = corpus.config.get("route", "weights")
    if skill.is_niche:
        hits = route.route(conn, case.prompt, k=3, niche=True, harness=harness, weights=weights)
    else:
        hits = route.route(conn, case.prompt, k=3, tier="atomic", harness=harness, weights=weights)
    if skill.name not in [hit.name for hit in hits]:
        return _check("skill", False, f"expected {skill.name} in the top 3, got {_names(hits)}")
    if router is not None and skill.name not in router.routes:
        return _check("skill", False, f"router {router.name} does not list {skill.name} in routes")
    return _check("skill", True, f"{skill.name} is in the top 3: {_names(hits)}")


def _context_checks(corpus: skilllib.Corpus, case: Case, loaded: list[skilllib.Skill],
                    harness: str | None) -> list[dict]:
    text = "".join(skilllib.compose_body(corpus, skill, harness) for skill in loaded)
    checks = [_check("context", needle in text, f"must contain {needle!r}") for needle in case.context_must_contain]
    checks += [_check("context", needle not in text, f"must not contain {needle!r}")
               for needle in case.context_must_not_contain]
    return checks


def _structured_transcript(raw: object, case: Case, known_harnesses: dict) -> Transcript:
    if not isinstance(raw, dict) or set(raw) != {"harness", "events"} or not isinstance(raw["events"], list):
        raise ValueError("expected an object with a harness and an events array")
    harness = _text(raw, "harness", required=True)
    if case.harness is not None and harness != case.harness:
        raise ValueError(f"expected harness {case.harness!r}, got {harness!r}")
    if harness not in known_harnesses:
        raise ValueError(f"unknown harness {harness!r}")
    loaded, evidence = [], []
    for index, event in enumerate(raw["events"]):
        where = f"events[{index}]."
        if not isinstance(event, dict):
            raise ValueError(f"events[{index}] must be an object")
        kind = _text(event, "type", required=True, where=where)
        if kind == "skill_load":
            loaded.append(_text(event, "skill", required=True, where=where))
        elif kind == "assistant":
            evidence.append((kind, _text(event, "text", required=True, where=where)))
        elif kind == "tool_call":
            _text(event, "tool", required=True, where=where)
            evidence.append((kind, _text(event, "input", required=True, where=where)))
        else:
            raise ValueError(f"{where}unknown event type {kind!r}")
    return Transcript(loaded=tuple(loaded), evidence=tuple(evidence))


def _transcript(transcripts: Path | None, case: Case, known_harnesses: dict) -> Transcript | None:
    if transcripts is None:
        return None
    for suffix in TRANSCRIPT_SUFFIXES:
        path = transcripts / f"{case.id}{suffix}"
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
            if suffix == ".json":
                return _structured_transcript(json.loads(text), case, known_harnesses)
            return Transcript(text)
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
    return None


def _skip(name: str, detail: str) -> dict:
    return {"check": name, "status": "skip", "detail": detail}


def _behavior_check(behavior: Behavior, transcript: Transcript | None) -> dict:
    name = f"behavior:{behavior.id}"
    if transcript is None:
        return _skip(name, "no transcript")
    text = transcript.text(behavior.source)
    if text is None:
        return _skip(name, f"structured transcript required for {behavior.source} evidence")
    failures = []
    if behavior.must_match is not None and not re.search(behavior.must_match, text):
        failures.append(f"no match for {behavior.must_match!r}")
    if behavior.must_not_match is not None and re.search(behavior.must_not_match, text):
        failures.append(f"forbidden match for {behavior.must_not_match!r}")
    return _check(name, not failures, "; ".join(failures) or behavior.description)


def _load_check(corpus: skilllib.Corpus, name: str, transcript: Transcript | None) -> dict:
    check = f"transcript:load:{name}"
    if corpus.get(name) is None:
        return _check(check, False, f"unknown skill {name!r}")
    if transcript is None or transcript.plain_text is not None:
        return _skip(check, "no structured transcript")
    seen = ", ".join(transcript.loaded) or "none"
    return _check(check, name in transcript.loaded, f"expected {name}, observed loads: {seen}")


def _transcript_checks(corpus: skilllib.Corpus, case: Case, transcripts: Path | None) -> list[dict]:
    try:
        transcript = _transcript(transcripts, case, corpus.config.harnesses)
    except ValueError as exc:
        return [_check("transcript:fixture", False, str(exc))]
    return ([_load_check(corpus, name, transcript) for name in case.transcript_must_load]
            + [_behavior_check(behavior, transcript) for behavior in case.behaviors])


def _run_case(corpus: skilllib.Corpus, conn, case: Case, transcripts: Path | None) -> CaseResult:
    checks: list[dict] = []
    harness = case.harness if case.harness in corpus.config.harnesses else None
    if case.harness and harness is None:
        checks.append(_check("harness", False, f"unknown harness {case.harness!r}"))

    router = corpus.get(case.router) if case.router else None
    if case.router and (router is None or not router.is_router):
        checks.append(_check("router", False, f"unknown router {case.router!r}"))
        router = None
    skill = corpus.get(case.skill) if case.skill else None
    if case.skill and (skill is None or skill.is_router):
        checks.append(_check("skill", False, f"unknown skill {case.skill!r}"))
        skill = None

    if router is not None:
        checks.append(_router_check(corpus, conn, case))
    if skill is not None:
        checks.append(_skill_check(corpus, conn, case, skill, router, harness))
    checks += _context_checks(corpus, case, [s for s in (router, skill) if s is not None], harness)
    checks += _transcript_checks(corpus, case, transcripts)
    return CaseResult(case.id, all(c["status"] != "fail" for c in checks), checks)


def run_cases(corpus: skilllib.Corpus, conn, cases: list[Case], transcripts: Path | None = None) -> list[CaseResult]:
    """Grade each case. Returns one CaseResult per case, in order; a case passes when no check fails."""
    return [_run_case(corpus, conn, case, transcripts) for case in cases]
