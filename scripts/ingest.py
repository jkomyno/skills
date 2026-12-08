"""Stage third-party skills for review.

'add' fetches a skill, normalises it, records where it came from, measures
its overlap with the corpus, and writes all of that under staging/<name>/.
Nothing under skills/ changes until 'accept', and 'accept' asks first.
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import attribution
import skilllib
from skilllib import ATTRIBUTION_FILE, OPENAI_YAML, SKILL_FILE, Corpus, Skill

STAGING = "staging"
STAGE_FILE = "stage.json"
PROPOSAL_FILE = "PROPOSAL.md"
PATCH_FILE = "condense.patch"
MAX_FILES = 200
MAX_BYTES = 5 * 1024 * 1024
MAX_RAW_BYTES = 1024 * 1024
NOVELTY_THRESHOLD = 0.35  # a section less similar than this to every target section is new material
MIN_SECTION_TOKENS = 12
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
    """Split a markdown body into (heading line, full section text) at level 1-3 headings."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    fenced = False
    for line in body.strip().split("\n"):
        if line.lstrip().startswith(chr(96) * 3):
            fenced = not fenced
        if not fenced and re.match(r"#{1,3} ", line):
            sections.append((line, [line]))
        else:
            sections[-1][1].append(line)
    return [(heading, "\n".join(lines).strip()) for heading, lines in sections if "\n".join(lines).strip()]


def novel_sections(candidate_body: str, target_body: str) -> list[tuple[str, str, float]]:
    """Candidate sections with no close counterpart in the target.

    Returns (heading, text, highest similarity to any target section).
    """
    import audit_overlap

    candidate = split_sections(candidate_body)
    target = split_sections(target_body)
    docs = {f"c{i}": text for i, (_, text) in enumerate(candidate)}
    docs.update({f"t{i}": text for i, (_, text) in enumerate(target)})
    vectors = audit_overlap.tfidf_vectors(docs)
    novel = []
    for i, (heading, text) in enumerate(candidate):
        if len(audit_overlap.tokenize(text)) < MIN_SECTION_TOKENS:
            continue
        closest = max((audit_overlap.cosine(vectors[f"c{i}"], vectors[f"t{j}"]) for j in range(len(target))),
                      default=0.0)
        if closest < NOVELTY_THRESHOLD:
            novel.append((heading, text, round(closest, 4)))
    return novel


def build_patch(target: Skill, novel: list[tuple[str, str, float]], source: str, upstream_name: str) -> str:
    """Unified diff that appends the novel sections to the target and marks it adapted."""
    path = target.path / SKILL_FILE
    old = path.read_text(encoding="utf-8")
    if not old.endswith("\n"):
        raise SystemExit(f"{target.rel}/{SKILL_FILE} does not end with a newline; fix that first")
    raw, _ = skilllib.split_frontmatter(old)
    flipped = re.sub(r"^([ \t]+origin:[ \t]*)original[ \t]*$", r"\1adapted", raw, count=1, flags=re.M)
    new = old.replace(raw, flipped, 1).rstrip("\n") + "\n"
    new += (f"\n<!-- Proposed: material from {upstream_name} ({source}). "
            "Rewrite it to fit this skill before committing. -->\n")
    for _heading, text, _score in novel:
        new += f"\n{text}\n"
    rel = f"{target.rel}/{SKILL_FILE}"
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        fromfile=f"a/{rel}", tofile=f"b/{rel}"))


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
    if into and corpus.get(into) is None:
        raise SystemExit(f"--into: no skill named {into!r}")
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
    import audit_overlap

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

    mode, target_name, novel, patch_ok = "new", None, [], None
    if condense:
        mode = "condense"
        # A candidate that shares a name with an existing skill is a version of that skill.
        target_name = into or (name if corpus.get(name) else None) or next((p.a if p.b == name else p.b for p in pairs
                                    if not corpus.get(p.a if p.b == name else p.b).is_router), None)
        target = corpus.get(target_name) if target_name else None
        if target is None:
            raise SystemExit(f"--condense: no skill named {target_name!r} to condense into"
                             if target_name else "--condense: the corpus has no skill to condense into")
        novel = novel_sections(candidate.body, target.body)
        if novel:
            patch = build_patch(target, novel, fetched.source, facts["upstream_name"])
            (stage_dir / PATCH_FILE).write_text(patch, encoding="utf-8")
            patch_ok = subprocess.run(["git", "apply", "--check", str(stage_dir / PATCH_FILE)], cwd=corpus.root,
                                      capture_output=True).returncode == 0

    info = {
        "name": name, "tier": tier, "mode": mode, "target": target_name, "source": fetched.source,
        "commit": fetched.commit, "license": facts["license"], "upstream_name": facts["upstream_name"],
        "staged": (today or datetime.date.today()).isoformat(),
    }
    (stage_dir / STAGE_FILE).write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    (stage_dir / PROPOSAL_FILE).write_text(
        render_proposal(corpus, info, facts, files, pairs, problems, novel, patch_ok), encoding="utf-8")
    return stage_dir


def recommend(corpus: Corpus, name: str, pairs: list, license_id: str) -> str:
    """One-line recommendation from the license and the closest existing skill."""
    if license_id == "UNKNOWN":
        return ("**Do not accept yet.** No license was found. Confirm the license with the author and record it "
                "in ATTRIBUTION.md, or reject and link to the source instead.")
    body_bar = corpus.config.get("audit", "body_threshold")
    trigger_bar = corpus.config.get("audit", "trigger_threshold")
    for pair in pairs:
        other = pair.a if pair.b == name else pair.b
        if pair.body >= body_bar:
            return (f"**Condense or reject.** It says much the same as `{other}` (body {pair.body:.2f}). "
                    f"Stage it again with `--condense --into {other}`, or reject it.")
        if pair.trigger >= trigger_bar and not corpus.get(other).is_router:
            return (f"**Differentiate first.** Its description competes with `{other}` (trigger {pair.trigger:.2f}). "
                    "Rewrite the description so the two do not answer the same prompts, then accept.")
    return "**Accept as a new skill** once the checklist below is done."


def render_proposal(corpus: Corpus, info: dict, facts: dict, files: list[str], pairs: list,
                    problems: list, novel: list, patch_ok: bool | None) -> str:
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
    if info["mode"] == "condense" and novel:
        lines.append(f"**Review the patch.** `{PATCH_FILE}` appends {len(novel)} section(s) that `{info['target']}` "
                     "does not cover. It is a proposal, not an edit: nothing has been applied.")
    elif info["mode"] == "condense":
        lines.append(f"**Reject.** Nothing in this skill is new relative to `{info['target']}`. No patch was written.")
    else:
        lines.append(recommend(corpus, name, pairs, facts["license"]))

    lines += ["", "## Closest existing skills", ""]
    if pairs:
        lines += ["| Skill | Tier | Trigger | Body | Shared terms |", "| --- | --- | --- | --- | --- |"]
        for pair in pairs[:5]:
            other = pair.a if pair.b == name else pair.b
            lines.append(f"| `{other}` | {corpus.get(other).tier} | {pair.trigger:.2f} | {pair.body:.2f} "
                         f"| {', '.join(pair.shared_terms)} |")
        lines += ["", f"Thresholds: trigger {corpus.config.get('audit', 'trigger_threshold')}, "
                      f"body {corpus.config.get('audit', 'body_threshold')}."]
    else:
        lines.append("The corpus is empty; nothing to compare against.")

    if info["mode"] == "condense" and novel:
        lines += ["", "## Condense patch", "",
                  "| Section | Closest match in target |", "| --- | --- |",
                  *(f"| {heading.lstrip('# ') or '(opening text)'} | {score:.2f} |" for heading, _t, score in novel),
                  "", "The patch appends the upstream text verbatim and flips `metadata.origin` to `adapted`. "
                  "After accepting, rewrite the appended text to fit the skill, in the same commit.",
                  "" if patch_ok else "\n**The patch does not apply cleanly to the working tree.** "
                                      "Stage again after committing or stashing changes to the target."]

    lines += ["", "## Lint", ""]
    lines += [f"- {p.level}[{p.code}]: {p.message}" for p in problems] or ["No findings."]
    if facts["dropped_keys"]:
        lines += ["", f"Dropped upstream frontmatter keys: {', '.join(facts['dropped_keys'])}."]

    risky = [f for f in files if f.startswith("scripts/") or f.endswith((".sh", ".py", ".js", ".ts", ".rb"))]
    if risky:
        lines += ["", "## Executable content", "",
                  "This skill ships code. Read it before accepting; agents will be told to run it.", "",
                  *(f"- `skill/{f}`" for f in risky)]

    lines += [
        "", "## Before accepting", "",
        f"- [ ] Read `skill/{SKILL_FILE}` in full.",
        f"- [ ] Replace the TODO in `skill/{ATTRIBUTION_FILE}` under \"What was adapted\".",
        "- [ ] Confirm the license above is right and allows adaptation.",
        "- [ ] Fix every lint finding listed above, in the staged copy.",
    ]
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
    if not index.is_file() or attribution.INDEX_START not in index.read_text(encoding="utf-8"):
        blockers.append(f"top-level {ATTRIBUTION_FILE} is missing or has no index markers")
    notice = {n.lower() for n in corpus.config.get("attribution", "notice_licenses")}
    has_notice = (skill_dir / attribution.LICENSE_UPSTREAM).is_file()
    if any(e.license.lower() in notice for e in entries) and not has_notice:
        blockers.append(f"{attribution.LICENSE_UPSTREAM}: the license requires its notice; add the upstream text")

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
        patch = stage_dir / PATCH_FILE
        if target is None:
            blockers.append(f"target skill {info['target']!r} no longer exists")
        if not patch.is_file():
            blockers.append("no condense patch was staged (nothing novel); reject, or accept with --as-new")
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
        added = sum(1 for ln in patch.read_text(encoding="utf-8").splitlines()
                    if ln.startswith("+") and not ln.startswith("+++"))
        if not confirm(f"Apply {PATCH_FILE} to {target.rel}/{SKILL_FILE} (+{added} lines)?", yes):
            return 1
        applied = subprocess.run(["git", "apply", str(patch)], cwd=root, capture_output=True, text=True)
        if applied.returncode != 0:
            print(f"patch no longer applies; stage it again.\n{applied.stderr.strip()}", file=sys.stderr)
            return 1
        _merge_attribution(target, skill_dir)
        print(f"patched {target.rel}/{SKILL_FILE} and recorded the source in {target.rel}/{ATTRIBUTION_FILE}")
        follow_up = [f"rewrite the appended text in {target.rel}/{SKILL_FILE} so it reads as one skill"]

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
    for path in sorted((root / STAGING).glob(f"*/{STAGE_FILE}")):
        try:
            info = json.loads(path.read_text(encoding="utf-8"))
            text = (path.parent / "skill" / ATTRIBUTION_FILE).read_text(encoding="utf-8")
        except (OSError, json.JSONDecodeError):
            continue
        entries = attribution.parse_entries(text)
        info["ready"] = bool(entries) and not any(attribution.entry_problems(e) for e in entries)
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
        state = "ready to accept" if info["ready"] else "attribution incomplete"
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
                        help="also propose a patch folding its new material into the closest existing skill")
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
