"""Stage third-party skills for review.

'add' fetches a skill, normalises it, records where it came from, measures
its overlap with the corpus, and writes all of that under staging/<name>/.
Nothing under skills/ changes until 'accept', and 'accept' asks first.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

import attribution
import audit_overlap
import skilllib
from skilllib import ATTRIBUTION_FILE, OPENAI_YAML, SKILL_FILE, Corpus, Skill
from terms import tokenize

STAGING = "staging"
STAGE_FILE = "stage.json"
PROPOSAL_FILE = "PROPOSAL.md"
PATCH_FILE = "condense.patch"  # stages created before editable target drafts
TARGET_DRAFT = Path("target") / SKILL_FILE
MAX_FILES = 200
MAX_BYTES = 5 * 1024 * 1024
MAX_RAW_BYTES = 1024 * 1024
NOVELTY_THRESHOLD = 0.35
MIN_IDEA_TOKENS = 7
IDEA_LIMIT = 8
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_LIST_ITEM = re.compile(r"(?m)^[ \t]*(?:[-+*]|[0-9]+[.)])[ \t]+")
ADAPTED_TODO = "- TODO: say what was kept, what was changed, and what was dropped."

_GITHUB_RE = re.compile(
    r"^https://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
    r"(?:/(?:tree|blob)/(?P<ref>[^/]+)(?:/(?P<path>.*?))?)?/?$"
)
_LICENSE_NAMES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "LICENSE-MIT", "LICENSE-APACHE")
_SPDX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]*$")


@dataclass
class Fetched:
    directory: Path  # local directory holding SKILL.md
    source: str  # what the attribution records
    commit: str
    owner: str
    license_text: str


# --------------------------------------------------------------------------
# Fetching. Fetched content is data: it is copied and parsed, never executed.
# --------------------------------------------------------------------------


def fetch(source: str, workdir: Path) -> Fetched:
    """Bring a skill directory onto local disk from a GitHub URL, an https URL, or a path."""
    match = _GITHUB_RE.match(source)
    if match:
        return _fetch_github(match, workdir)
    if source.startswith("http://"):
        raise SystemExit("refusing plain http; use an https URL")
    if source.startswith("https://"):
        return _fetch_raw(source, workdir)
    return _fetch_local(source)


def _git(args: list[str], cwd: Path) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env, timeout=180)
    if done.returncode != 0:
        raise SystemExit(f"git {' '.join(args[:2])} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout.strip()


def _fetch_github(match: re.Match, workdir: Path) -> Fetched:
    owner, repo, ref = match["owner"], match["repo"], match["ref"] or "HEAD"
    sub = (match["path"] or "").strip("/")
    if sub.endswith(SKILL_FILE):
        sub = sub[: -len(SKILL_FILE)].strip("/")
    clone = workdir / "clone"
    clone.mkdir()
    _git(["init", "--quiet"], clone)
    _git(["fetch", "--quiet", "--depth", "1", f"https://github.com/{owner}/{repo}.git", ref], clone)
    _git(["checkout", "--quiet", "FETCH_HEAD"], clone)
    commit = _git(["rev-parse", "HEAD"], clone)
    directory = (clone / sub).resolve()
    if not directory.is_relative_to(clone.resolve()) or not (directory / SKILL_FILE).is_file():
        found = sorted(p.parent.relative_to(clone).as_posix() for p in clone.rglob(SKILL_FILE)
                       if ".git" not in p.parts)[:20]
        hint = "\n  ".join(found) if found else "(none)"
        raise SystemExit(f"no {SKILL_FILE} at '{sub or '.'}' in {owner}/{repo}. Skills found:\n  {hint}")
    permalink = f"https://github.com/{owner}/{repo}/tree/{commit}" + (f"/{sub}" if sub else "")
    return Fetched(directory, permalink, commit, owner, _find_license(directory, clone))


def _fetch_raw(url: str, workdir: Path) -> Fetched:
    request = urllib.request.Request(url, headers={"User-Agent": "skills-cli"})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - https only, checked above
        data = response.read(MAX_RAW_BYTES + 1)
    if len(data) > MAX_RAW_BYTES:
        raise SystemExit(f"{url}: larger than {MAX_RAW_BYTES} bytes; not a skill file")
    directory = workdir / "raw"
    directory.mkdir()
    (directory / SKILL_FILE).write_bytes(data)
    return Fetched(directory, url, "", urllib.parse.urlsplit(url).netloc, "")


def _fetch_local(source: str) -> Fetched:
    path = Path(source).expanduser()
    directory = path.parent if path.name == SKILL_FILE else path
    if not (directory / SKILL_FILE).is_file():
        raise SystemExit(f"{source}: no {SKILL_FILE} found")
    top = directory.resolve()
    for parent in [top, *top.parents][:6]:
        if (parent / ".git").exists():
            top = parent
            break
    else:
        top = directory.resolve()
    return Fetched(directory.resolve(), source, "", "", _find_license(directory.resolve(), top))


def _find_license(directory: Path, top: Path) -> str:
    """Text of the license file nearest the skill, searching up to 'top'."""
    current = directory
    while True:
        for name in _LICENSE_NAMES:
            candidate = current / name
            if candidate.is_file() and not candidate.is_symlink():
                return candidate.read_text(encoding="utf-8", errors="replace")
        if current == top or current.parent == current:
            return ""
        current = current.parent


def detect_license(text: str) -> str:
    """Best-effort SPDX identifier for a license text, or 'UNKNOWN'."""
    flat = " ".join(text.split()).lower()
    if not flat:
        return "UNKNOWN"
    if "apache license" in flat and "version 2.0" in flat:
        return "Apache-2.0"
    if "mit license" in flat or "permission is hereby granted, free of charge" in flat:
        return "MIT"
    if "redistribution and use in source and binary forms" in flat:
        return "BSD-3-Clause" if "neither the name" in flat else "BSD-2-Clause"
    if "permission to use, copy, modify, and/or distribute" in flat or "isc license" in flat:
        return "ISC"
    if "mozilla public license" in flat and "2.0" in flat:
        return "MPL-2.0"
    if "gnu affero general public license" in flat:
        return "AGPL-3.0"
    if "gnu lesser general public license" in flat:
        return "LGPL-3.0" if "version 3" in flat else "LGPL-2.1"
    if "gnu general public license" in flat:
        return "GPL-3.0" if "version 3" in flat else "GPL-2.0"
    if "creative commons" in flat and "cc0" in flat.replace(" ", ""):
        return "CC0-1.0"
    if "this is free and unencumbered software released into the public domain" in flat:
        return "Unlicense"
    return "UNKNOWN"


def copy_tree(source: Path, dest: Path) -> list[str]:
    """Copy regular files only, with size and count limits. Returns relative paths."""
    copied: list[str] = []
    total = 0
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if ".git" in rel.parts or path.is_symlink() or not path.is_file():
            continue
        total += path.stat().st_size
        if len(copied) >= MAX_FILES or total > MAX_BYTES:
            raise SystemExit(f"{source.name}: more than {MAX_FILES} files or {MAX_BYTES} bytes; not staging it")
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        copied.append(rel.as_posix())
    return copied


# --------------------------------------------------------------------------
# Normalising and staging
# --------------------------------------------------------------------------


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[: skilllib.MAX_NAME_CHARS].strip("-")


def normalise(fetched: Fetched, name: str | None, tier: str, requires_cli: str | None) -> tuple[dict, str, dict]:
    """Rewrite upstream frontmatter into the corpus format.

    Returns (frontmatter, body, facts) where facts carries the upstream name,
    authors, detected license, and the frontmatter keys that were dropped.
    """
    skill_file = fetched.directory / SKILL_FILE
    if skill_file.is_symlink():
        raise SystemExit(f"{SKILL_FILE} is a symlink; refusing to follow it out of the skill directory")
    try:
        raw, body = skilllib.split_frontmatter(skill_file.read_text(encoding="utf-8"))
        upstream = skilllib.parse_frontmatter(raw, strict=False)
    except UnicodeDecodeError:
        raise SystemExit(f"upstream {SKILL_FILE} is not UTF-8 text") from None
    except skilllib.FrontmatterError as exc:
        raise SystemExit(f"upstream {SKILL_FILE} has no usable frontmatter: {exc}") from None
    upstream_meta = upstream.get("metadata") if isinstance(upstream.get("metadata"), dict) else {}
    upstream_name = str(upstream.get("name") or fetched.directory.name)
    name = name or slugify(upstream_name)
    if not skilllib.NAME_RE.match(name):
        raise SystemExit(f"cannot derive a valid skill name from {upstream_name!r}; pass --name")

    frontmatter: dict = {"name": name, "description": " ".join(str(upstream.get("description") or "").split())}
    kept = {"name", "description", "metadata"}
    for key in ("license", "compatibility", "allowed-tools"):
        if isinstance(upstream.get(key), str):
            frontmatter[key] = upstream[key]
            kept.add(key)
    frontmatter["disable-model-invocation"] = True
    metadata = {"origin": "adapted"}
    tags = upstream_meta.get("tags")
    if isinstance(tags, list):
        tags = ", ".join(str(t) for t in tags)
    if isinstance(tags, str) and tags.strip():
        metadata["tags"] = tags.strip()
    if tier == "niche":
        metadata["requires-cli"] = requires_cli or name.split("-")[0]
    frontmatter["metadata"] = metadata

    declared = upstream.get("license") if isinstance(upstream.get("license"), str) else ""
    license_id = detect_license(fetched.license_text)
    if license_id == "UNKNOWN" and declared and _SPDX_RE.match(declared):
        license_id = declared
    authors = upstream.get("author") or upstream_meta.get("author") or fetched.owner or "TODO"
    facts = {
        "upstream_name": upstream_name,
        "authors": str(authors),
        "license": license_id,
        "dropped_keys": sorted(set(upstream) - kept - {"disable-model-invocation"}),
    }
    return frontmatter, body, facts


def _openai_yaml(name: str, description: str) -> str:
    display = json.dumps(name.replace("-", " ").title())
    short = json.dumps(description[:77].rstrip() + "..." if len(description) > 80 else description)
    return (f"interface:\n  display_name: {display}\n  short_description: {short}\n"
            "policy:\n  allow_implicit_invocation: false\n")


def split_sections(body: str) -> list[tuple[str, str]]:
    """Split a Markdown body into level 1–3 sections and omit fenced examples."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    fence = ""
    for line in body.splitlines():
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if marker:
            fence = marker[1]
            sections[-1][1].append("")
        elif re.match(r"#{1,3} ", line):
            sections.append((line, []))
        else:
            sections[-1][1].append(line)
    prose = [(heading, "\n".join(lines).strip()) for heading, lines in sections]
    return [(heading, text) for heading, text in prose if heading or text]


def _ideas(body: str) -> list[tuple[str, str]]:
    ideas = []
    for heading, text in split_sections(body):
        text = _LIST_ITEM.sub("\n\n", text)
        for paragraph in re.split(r"\n[ \t]*\n", text):
            idea = " ".join(paragraph.split())
            if idea and not idea.startswith(("<!--", "|", "#")):
                ideas.append((heading.lstrip("# ") or "Opening text", idea))
    return ideas


@dataclass(frozen=True)
class Addition:
    heading: str
    text: str
    closest_skill: str
    similarity: float


def propose_additions(candidate: Skill, coverage: list[Skill], target: Skill) -> list[Addition]:
    """Find uncovered ideas with the overlap audit's shared TF-IDF model."""
    incoming = _ideas(candidate.body)
    references = [(skill.name, text) for skill in coverage for _, text in _ideas(skill.body)]
    vectors = audit_overlap.tfidf_vectors({
        **{f"in:{i}": text for i, (_, text) in enumerate(incoming)},
        **{f"ref:{i}": text for i, (_, text) in enumerate(references)},
        "target": f"{target.name} {target.description} {target.body}",
        **{f"topic:{i}": f"{heading} {text}" for i, (heading, text) in enumerate(incoming)},
    })
    ranked = []
    for i, (heading, text) in enumerate(incoming):
        if len(tokenize(text)) < MIN_IDEA_TOKENS:
            continue
        vector = vectors[f"in:{i}"]
        closest, skill = max(
            ((audit_overlap.cosine(vector, vectors[f"ref:{j}"]), name)
             for j, (name, _) in enumerate(references)),
            default=(0.0, ""),
        )
        if closest < NOVELTY_THRESHOLD:
            affinity = audit_overlap.cosine(vectors[f"topic:{i}"], vectors["target"])
            ranked.append((affinity, Addition(heading, text, skill, closest)))
    return [idea for _, idea in sorted(ranked, key=lambda row: -row[0])]


def candidate_problems(corpus: Corpus, candidate: Skill) -> list[skilllib.Problem]:
    """Lint findings for a staged candidate as if it already sat in the corpus.

    The staged directory is named 'skill', and a new atomic skill is not yet
    routed; both are expected at this stage and are left out.
    """
    trial = Corpus(corpus.root, corpus.config, [*corpus.skills, candidate], [], corpus.shared_addenda)
    return [
        p for p in skilllib.validate(trial)
        if p.where == candidate.rel and p.code != "orphan"
        and not (p.code == "name" and "directory name" in p.message)
    ]


def stage(corpus: Corpus, source: str, *, name: str | None = None, niche: bool = False,
          requires_cli: str | None = None, condense: bool = False, into: str | None = None,
          force: bool = False, today: datetime.date | None = None) -> Path:
    """Fetch, normalise, and stage one skill. Returns the staging directory.

    A run that fails part-way removes what it wrote, so a retry is not blocked.
    """
    if into:
        target = corpus.get(into)
        if target is None:
            raise SystemExit(f"--into: no skill named {into!r}")
        if target.is_router:
            raise SystemExit("--into: choose an atomic or niche skill")
    created: list[Path] = []
    try:
        return _stage(corpus, source, created, name=name, niche=niche, requires_cli=requires_cli,
                      condense=condense, into=into, force=force, today=today)
    except BaseException:
        for path in created:
            shutil.rmtree(path, ignore_errors=True)
        raise


def _stage(corpus: Corpus, source: str, created: list[Path], *, name: str | None, niche: bool,
           requires_cli: str | None, condense: bool, into: str | None, force: bool,
           today: datetime.date | None) -> Path:
    tier = "niche" if niche else "atomic"
    with tempfile.TemporaryDirectory() as tmp:
        fetched = fetch(source, Path(tmp))
        frontmatter, body, facts = normalise(fetched, name, tier, requires_cli)
        name = frontmatter["name"]
        if corpus.get(name) and not condense:
            raise SystemExit(f"a skill named {name!r} already exists; pass --name to stage it under another name, "
                             "or --condense to propose merging into an existing skill")
        stage_dir = corpus.root / STAGING / name
        if stage_dir.exists():
            if not force:
                raise SystemExit(f"{name} is already staged; reject it first or pass --force")
            shutil.rmtree(stage_dir)
        created.append(stage_dir)
        skill_dir = stage_dir / "skill"
        files = copy_tree(fetched.directory, skill_dir)
        if condense:
            shutil.copytree(skill_dir, stage_dir / "upstream")
        upstream_addenda = skill_dir / skilllib.ADDENDA_DIR
        if upstream_addenda.is_dir():  # upstream files there are not harness addenda in this corpus's sense
            shutil.rmtree(upstream_addenda)
        (skill_dir / SKILL_FILE).write_text(skilllib.render_skill(frontmatter, body), encoding="utf-8")
        (skill_dir / OPENAI_YAML).parent.mkdir(parents=True, exist_ok=True)
        (skill_dir / OPENAI_YAML).write_text(_openai_yaml(name, frontmatter["description"]), encoding="utf-8")
        if fetched.license_text.strip():
            (skill_dir / attribution.LICENSE_UPSTREAM).write_text(fetched.license_text, encoding="utf-8")
        fields = {
            "upstream-name": facts["upstream_name"],
            "authors": facts["authors"],
            "license": facts["license"],
            "retrieved": (today or datetime.date.today()).isoformat(),
            "commit": fetched.commit,
        }
        entry = attribution.render_entry(fetched.source, fields, ADAPTED_TODO)
        (skill_dir / ATTRIBUTION_FILE).write_text(attribution.render_file([entry]), encoding="utf-8")

    candidate = skilllib.load_skill(skill_dir, tier, corpus.root)
    existing = [s for s in corpus.skills if s.name != name]
    pairs = audit_overlap.compare(candidate, existing, corpus.config)
    problems = candidate_problems(corpus, candidate)

    info = {
        "name": name, "tier": tier, "mode": "condense" if condense else "new", "target": None,
        "source": fetched.source, "commit": fetched.commit, "license": facts["license"],
        "upstream_name": facts["upstream_name"], "staged": (today or datetime.date.today()).isoformat(),
    }
    additions = []
    if condense:
        targets = {skill.name for skill in corpus.by_tier(tier)}
        pair = next((p for p in pairs if _peer(p, name) in targets), None)
        target_name = into or (name if name in targets else None) or (_peer(pair, name) if pair else None)
        target = corpus.get(target_name) if target_name else None
        if target is None:
            raise SystemExit(f"--condense: no {tier} skill to update; use --into to select a target")
        coverage = corpus.by_tier("atomic")
        if target.is_niche:
            coverage.append(target)
        additions = propose_additions(candidate, coverage, target)
        info.update(target=target.name, target_sha256=None)
        if additions:
            baseline = (target.path / SKILL_FILE).read_bytes()
            draft = stage_dir / TARGET_DRAFT
            draft.parent.mkdir()
            draft.write_bytes(baseline)
            info["target_sha256"] = hashlib.sha256(baseline).hexdigest()

    (stage_dir / STAGE_FILE).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    (stage_dir / PROPOSAL_FILE).write_text(
        render_proposal(corpus, info, facts, files, pairs, problems, additions), encoding="utf-8")
    return stage_dir


def _peer(pair: audit_overlap.Pair, name: str) -> str:
    return pair.a if pair.b == name else pair.b


def recommend(corpus: Corpus, name: str, pairs: list, license_id: str) -> str:
    """One-line recommendation from the license and the closest existing skill."""
    if license_id == "UNKNOWN":
        return ("**Do not accept yet.** No license was found. Confirm the license with the author and record it "
                "in ATTRIBUTION.md, or reject and link to the source instead.")
    body_bar = corpus.config.get("audit", "body_threshold")
    trigger_bar = corpus.config.get("audit", "trigger_threshold")
    for pair in pairs:
        other = _peer(pair, name)
        if pair.body >= body_bar:
            if corpus.get(other).is_router:
                return f"**Review the overlap.** The body repeats router `{other}` ({pair.body:.2f})."
            return (f"**Condense or reject.** It says much the same as `{other}` (body {pair.body:.2f}). "
                    f"Stage it again with `--condense --into {other}`, or reject it.")
        if pair.trigger >= trigger_bar and not corpus.get(other).is_router:
            return (f"**Differentiate first.** Its description competes with `{other}` (trigger {pair.trigger:.2f}). "
                    "Rewrite the description so the two do not answer the same prompts, then accept.")
    return "**Accept as a new skill** once the checklist below is done."


def render_proposal(corpus: Corpus, info: dict, facts: dict, files: list[str], pairs: list,
                    problems: list, additions: list[Addition]) -> str:
    name = info["name"]
    lines = [
        f"# Proposal: {name}", "",
        f"- Source: {info['source']}",
        f"- Upstream name: {facts['upstream_name']}",
        f"- Authors: {facts['authors']}",
        f"- License: {facts['license']}",
        f"- Staged as: {info['tier']}" + (f", condense into `{info['target']}`" if info["mode"] == "condense" else ""),
        "", "## Recommendation", "",
    ]
    if info["mode"] == "condense":
        if facts["license"] == "UNKNOWN":
            lines.append("**Confirm the upstream license before accepting.**")
        if additions:
            lines.append(f"**Review suggested additions to `{info['target']}`.** "
                         f"Work the ideas that fit into `{TARGET_DRAFT}`.")
        else:
            lines.append("**Reject.** The overlap scan found no uncovered prose ideas. No target draft was written.")
    else:
        lines.append(recommend(corpus, name, pairs, facts["license"]))

    lines += ["", "## Closest existing skills", ""]
    if pairs:
        lines += ["| Skill | Tier | Trigger | Body | Shared terms |", "| --- | --- | --- | --- | --- |"]
        for pair in pairs[:5]:
            other = _peer(pair, name)
            lines.append(f"| `{other}` | {corpus.get(other).tier} | {pair.trigger:.2f} | {pair.body:.2f} "
                         f"| {', '.join(pair.shared_terms)} |")
        lines += ["", f"Thresholds: trigger {corpus.config.get('audit', 'trigger_threshold')}, "
                      f"body {corpus.config.get('audit', 'body_threshold')}."]
    else:
        lines.append("The corpus is empty; nothing to compare against.")

    if additions:
        target_name = info["target"]
        match = next((p for p in pairs if _peer(p, name) == target_name), None)
        evidence = (f"Trigger overlap {match.trigger:.2f} and body overlap {match.body:.2f} with the source."
                    if match else "The upstream and target have the same name.")
        lines += ["", f"## Suggested additions to `{target_name}`", "", evidence,
                  f"Review these source excerpts against the target's scope. Their closest existing match "
                  f"falls below {NOVELTY_THRESHOLD:.2f}. Order reflects lexical similarity to the target.", ""]
        by_section: dict[str, Addition] = {}
        for idea in additions:
            by_section.setdefault(idea.heading, idea)
        for idea in list(by_section.values())[:IDEA_LIMIT]:
            excerpt = idea.text if len(idea.text) <= 280 else idea.text[:277].rsplit(" ", 1)[0] + "…"
            closest = f"`{idea.closest_skill}` ({idea.similarity:.2f})" if idea.similarity else "no shared terms"
            lines.append(f"- From **{idea.heading}**. Consider incorporating: {excerpt} Closest match: {closest}.")
        if more := list(by_section)[IDEA_LIMIT:]:
            lines += ["", f"Other sections with potentially new ideas in `upstream/{SKILL_FILE}`.", "",
                      *(f"- {heading}" for heading in more)]

    lines += ["", "## Lint for the staged upstream skill", ""]
    lines += [f"- {p.level}[{p.code}]: {p.message}" for p in problems] or ["No findings."]
    if facts["dropped_keys"]:
        lines += ["", f"Dropped upstream frontmatter keys: {', '.join(facts['dropped_keys'])}."]

    risky = [f for f in files if f.startswith("scripts/") or f.endswith((".sh", ".py", ".js", ".ts", ".rb"))]
    if risky:
        lines += ["", "## Executable content", "",
                  "The upstream skill includes executable files. Inspect any code you intend to keep.", "",
                  *(f"- `skill/{f}`" for f in risky)]

    lines += [
        "", "## Before accepting", "",
        f"- [ ] Read `skill/{SKILL_FILE}` in full.",
        f"- [ ] Replace the TODO in `skill/{ATTRIBUTION_FILE}` under \"What was adapted\".",
        "- [ ] Confirm the license above is right and allows adaptation.",
    ]
    if additions:
        lines += [f"- [ ] Read `upstream/{SKILL_FILE}` for context and rewrite the selected ideas in `{TARGET_DRAFT}`.",
                  f"- [ ] Review the body changes with `git diff --no-index "
                  f"skills/{corpus.get(info['target']).tier}/{info['target']}/{SKILL_FILE} "
                  f"staging/{name}/{TARGET_DRAFT}`."]
    if info["mode"] == "new":
        lines.append("- [ ] Fix the staged skill's lint findings.")
    if info["mode"] == "new" and info["tier"] == "atomic":
        lines.append("- [ ] Decide which router will list it; an atomic skill no router names fails the lint.")
    lines += [
        "- [ ] Have at least two trigger cases ready for `evals/triggers/`.",
        "",
        f"Then: `python3 scripts/skills_cli.py accept {name}` or `python3 scripts/skills_cli.py reject {name}`.",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Accepting and rejecting
# --------------------------------------------------------------------------


def load_stage(root: Path, name: str) -> tuple[Path, dict]:
    if not skilllib.NAME_RE.match(name):
        raise SystemExit(f"{name!r} is not a staged skill name")
    stage_dir = root / STAGING / name
    try:
        return stage_dir, json.loads((stage_dir / STAGE_FILE).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise SystemExit(f"nothing staged under the name {name!r}; see: skills_cli.py staged") from None


def confirm(question: str, yes: bool) -> bool:
    """Ask before changing skills/. Without a terminal, only --yes proceeds."""
    if yes:
        return True
    if not sys.stdin.isatty():
        print("not applied: no terminal to confirm on; rerun with --yes", file=sys.stderr)
        return False
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def _reviewed_edit(corpus: Corpus, target: Skill, stage_dir: Path, baseline: str | None) -> str:
    draft = stage_dir / TARGET_DRAFT
    if baseline is None or not draft.is_file():
        raise ValueError("no target draft was staged; reject, or accept with --as-new")
    current = (target.path / SKILL_FILE).read_bytes()
    if hashlib.sha256(current).hexdigest() != baseline:
        raise ValueError("target changed since staging; restage against the current target")
    original = skilllib.split_frontmatter(current.decode("utf-8"))
    raw, body = skilllib.split_frontmatter(draft.read_text(encoding="utf-8"))
    if raw != original[0]:
        raise ValueError(f"edit only the body of {TARGET_DRAFT}; accept records the adaptation in frontmatter")
    if body.strip() == original[1].strip():
        raise ValueError(f"add the reviewed additions to {TARGET_DRAFT} before accepting")

    frontmatter = {**target.frontmatter, "metadata": {**target.metadata, "origin": "adapted"}}
    updated = replace(target, frontmatter=frontmatter, body=body)
    trial = replace(corpus, skills=[updated if skill.name == target.name else skill for skill in corpus.skills])
    if errors := [p for p in skilllib.errors(skilllib.validate(trial)) if p.where == target.rel]:
        raise ValueError(skilllib.format_problems(errors))
    new_raw = raw if target.origin == "adapted" else skilllib.dump_frontmatter(frontmatter)
    body = body.rstrip("\n")
    return f"---\n{new_raw}\n---\n\n{body}\n"


def accept(corpus: Corpus, name: str, *, yes: bool = False, as_new: bool = False) -> int:
    """Apply a staged proposal after confirmation. Returns a process exit code."""
    root = corpus.root
    stage_dir, info = load_stage(root, name)
    skill_dir = stage_dir / "skill"
    mode = "new" if as_new else info["mode"]
    entries = attribution.parse_entries((skill_dir / ATTRIBUTION_FILE).read_text(encoding="utf-8"))
    blockers = [f"{ATTRIBUTION_FILE}: {m}" for e in entries for m in attribution.entry_problems(e)]
    if not entries:
        blockers.append(f"{ATTRIBUTION_FILE}: no attribution entry")
    index = root / ATTRIBUTION_FILE
    if not index.is_file() or attribution.read_index(index.read_text(encoding="utf-8")) is None:
        blockers.append(f"top-level {ATTRIBUTION_FILE} is missing or has no index markers")
    notice = {n.lower() for n in corpus.config.get("attribution", "notice_licenses")}
    has_notice = (skill_dir / attribution.LICENSE_UPSTREAM).is_file()
    if any(e.license.lower() in notice for e in entries) and not has_notice:
        blockers.append(f"{attribution.LICENSE_UPSTREAM}: the license requires its notice; add the upstream text")

    target, edited = None, None
    patch = stage_dir / PATCH_FILE
    if mode == "new":
        dest = root / "skills" / info["tier"] / name
        if dest.exists():
            blockers.append(f"skills/{info['tier']}/{name} already exists")
        try:
            candidate = skilllib.load_skill(skill_dir, info["tier"], root)
            blockers += [str(p) for p in skilllib.errors(candidate_problems(corpus, candidate))]
        except skilllib.FrontmatterError as exc:
            blockers.append(f"{SKILL_FILE}: {exc}")
    else:
        target = corpus.get(info["target"])
        if target is None:
            blockers.append(f"target skill {info['target']!r} no longer exists")
        elif "target_sha256" in info:
            try:
                edited = _reviewed_edit(corpus, target, stage_dir, info["target_sha256"])
            except (OSError, ValueError) as exc:
                blockers.append(str(exc))
        elif not patch.is_file():
            blockers.append("no condense patch was staged; reject, or accept with --as-new")
    if blockers:
        print("cannot accept yet:\n" + "\n".join(f"  - {b}" for b in blockers), file=sys.stderr)
        return 1

    if mode == "new":
        if not confirm(f"Add skills/{info['tier']}/{name} from {info['source']}?", yes):
            return 1
        shutil.copytree(skill_dir, dest)
        print(f"added skills/{info['tier']}/{name}")
        follow_up = ["add trigger cases under evals/triggers/"]
        if info["tier"] == "atomic":
            follow_up.insert(0, "list it in a router (metadata.routes and the body)")
    else:
        target_file = target.path / SKILL_FILE
        if edited is None:
            if not confirm(f"Apply the staged {PATCH_FILE} to {target.rel}/{SKILL_FILE}?", yes):
                return 1
            applied = subprocess.run(["git", "apply", str(patch)], cwd=root, capture_output=True, text=True)
            if applied.returncode != 0:
                print(f"patch no longer applies; stage it again.\n{applied.stderr.strip()}", file=sys.stderr)
                return 1
        else:
            if not confirm(f"Apply the reviewed {TARGET_DRAFT} to {target.rel}/{SKILL_FILE}?", yes):
                return 1
            if hashlib.sha256(target_file.read_bytes()).hexdigest() != info["target_sha256"]:
                print("target changed since staging; restage against the current target", file=sys.stderr)
                return 1
            target_file.write_text(edited, encoding="utf-8")
        _merge_attribution(target, skill_dir)
        print(f"patched {target.rel}/{SKILL_FILE} and recorded the source in {target.rel}/{ATTRIBUTION_FILE}")
        follow_up = ["add trigger cases under evals/triggers/"]

    attribution.write_index(skilllib.load_corpus(root))
    shutil.rmtree(stage_dir)
    print("next: " + "; ".join([*follow_up, "run lint and eval", "commit"]))
    return 0


def _merge_attribution(target: Skill, staged_skill: Path) -> None:
    """Append the staged attribution entries and license notice to the target skill."""
    staged = (staged_skill / ATTRIBUTION_FILE).read_text(encoding="utf-8")
    entries = staged[staged.index("## "):].strip() + "\n"
    path = target.path / ATTRIBUTION_FILE
    if path.is_file():
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + entries, encoding="utf-8")
    else:
        path.write_text(attribution.render_file([entries]), encoding="utf-8")
    notice = staged_skill / attribution.LICENSE_UPSTREAM
    if notice.is_file():
        text = notice.read_text(encoding="utf-8")
        dest = target.path / attribution.LICENSE_UPSTREAM
        current = dest.read_text(encoding="utf-8") if dest.is_file() else ""
        if text.strip() not in current:
            dest.write_text((current.rstrip("\n") + "\n\n" if current.strip() else "") + text, encoding="utf-8")


def list_staged(root: Path) -> list[dict]:
    """Every staged candidate, with whether its attribution is ready."""
    found = []
    corpus = None
    for path in sorted((root / STAGING).glob(f"*/{STAGE_FILE}")):
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
            text = (path.parent / "skill" / ATTRIBUTION_FILE).read_text(encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            continue
        entries = attribution.parse_entries(text)
        info["ready"] = bool(entries) and not any(attribution.entry_problems(e) for e in entries)
        if info["ready"] and "target_sha256" in info:
            if corpus is None:
                corpus = skilllib.load_corpus(root)
            target = corpus.get(info["target"])
            try:
                if target is None:
                    raise ValueError("target skill missing")
                _reviewed_edit(corpus, target, path.parent, info["target_sha256"])
            except (OSError, ValueError) as exc:
                info.update(ready=False, pending=str(exc))
        found.append(info)
    return found


def run_add(args: argparse.Namespace) -> int:
    corpus = skilllib.load_corpus(args.root)
    stage_dir = stage(corpus, args.source, name=args.name, niche=args.niche, requires_cli=args.requires_cli,
                      condense=args.condense or bool(args.into), into=args.into, force=args.force)
    rel = stage_dir.relative_to(corpus.root).as_posix()
    print(f"staged {rel}/ (nothing under skills/ was changed)")
    proposal = (stage_dir / PROPOSAL_FILE).read_text(encoding="utf-8")
    recommendation = proposal.split("## Recommendation", 1)[1].split("##", 1)[0].strip()
    print(recommendation.replace("**", ""))
    print(f"read {rel}/{PROPOSAL_FILE}, then: skills_cli.py accept {stage_dir.name}  |  reject {stage_dir.name}")
    return 0


def run_staged(args: argparse.Namespace) -> int:
    staged = list_staged(skilllib.load_corpus(args.root).root)
    if args.json:
        print(json.dumps(staged, indent=2))
        return 0
    if not staged:
        print("nothing staged")
        return 0
    for info in staged:
        what = f"condense into {info['target']}" if info["mode"] == "condense" else f"new {info['tier']} skill"
        state = "ready to accept" if info["ready"] else info.get("pending", "attribution incomplete")
        print(f"{info['name']}  {what}  [{state}]  {info['source']}")
    return 0


def run_accept(args: argparse.Namespace) -> int:
    return accept(skilllib.load_corpus(args.root), args.name, yes=args.yes, as_new=args.as_new)


def run_reject(args: argparse.Namespace) -> int:
    root = skilllib.load_corpus(args.root).root
    stage_dir, _info = load_stage(root, args.name)
    shutil.rmtree(stage_dir)
    print(f"removed {stage_dir.relative_to(root).as_posix()}/")
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "stage a third-party skill for review (never changes skills/)"
    parser = sub.add_parser("add", help=helptext, description=helptext)
    parser.add_argument("source", help="GitHub URL of a skill directory, https URL of a SKILL.md, or a local path")
    parser.add_argument("--name", help="name to stage it under (default: the upstream name)")
    parser.add_argument("--niche", action="store_true", help="stage as a niche (tool-adjacent) skill")
    parser.add_argument("--requires-cli", metavar="BIN", help="CLI a niche skill belongs to (default: from the name)")
    parser.add_argument("--condense", action="store_true",
                        help="propose additions to an existing skill and stage a draft for review")
    parser.add_argument("--into", metavar="NAME", help="condense into this skill instead of the closest one")
    parser.add_argument("--force", action="store_true", help="replace an existing staged candidate of the same name")
    parser.set_defaults(func=run_add)

    helptext = "list staged candidates"
    parser = sub.add_parser("staged", help=helptext, description=helptext)
    parser.add_argument("--json", action="store_true", help="print as JSON")
    parser.set_defaults(func=run_staged)

    helptext = "apply a staged proposal after confirmation"
    parser = sub.add_parser("accept", help=helptext, description=helptext)
    parser.add_argument("name")
    parser.add_argument("--yes", action="store_true", help="apply without the interactive confirmation")
    parser.add_argument("--as-new", action="store_true",
                        help="add as a new skill even if it was staged with --condense")
    parser.set_defaults(func=run_accept)

    helptext = "discard a staged candidate"
    parser = sub.add_parser("reject", help=helptext, description=helptext)
    parser.add_argument("name")
    parser.set_defaults(func=run_reject)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="add"))
