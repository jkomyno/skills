"""Attribution records for adapted skills, and the checker CI runs.

A skill with metadata.origin "adapted" keeps an ATTRIBUTION.md beside its
SKILL.md. The file holds one entry per upstream source:

    ## <source url or path>

    - upstream-name: name
    - authors: Jane Doe
    - license: MIT
    - retrieved: 2026-12-08
    - commit: 0123abc

    ### What was adapted

    - Free text describing what was kept, changed, and dropped.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from dataclasses import dataclass

import skilllib
from skilllib import ATTRIBUTION_FILE, Corpus, Problem, Skill

LICENSE_UPSTREAM = "LICENSE.upstream"
INDEX_START = "<!-- attribution-index:start -->"
INDEX_END = "<!-- attribution-index:end -->"
REQUIRED_FIELDS = ("authors", "license", "retrieved")
UNKNOWN_LICENSES = {"", "unknown", "noassertion", "none", "todo"}
PLACEHOLDER = "TODO"

_ENTRY_RE = re.compile(r"^## +(.+?)\s*$", re.M)
_FIELD_RE = re.compile(r"^- +([a-z-]+): *(.*?)\s*$", re.M)
_ADAPTED_RE = re.compile(r"^### +What was adapted\s*$", re.M | re.I)


@dataclass(frozen=True)
class Entry:
    source: str
    fields: dict[str, str]
    adapted: str  # text of the "What was adapted" section

    @property
    def license(self) -> str:
        return self.fields.get("license", "")


def parse_entries(text: str) -> list[Entry]:
    """Parse the entries of a per-skill ATTRIBUTION.md."""
    text = text.replace("\r\n", "\n")
    matches = list(_ENTRY_RE.finditer(text))
    entries = []
    for i, match in enumerate(matches):
        chunk = text[match.end(): matches[i + 1].start() if i + 1 < len(matches) else len(text)]
        split = _ADAPTED_RE.search(chunk)
        head, adapted = (chunk[: split.start()], chunk[split.end():]) if split else (chunk, "")
        fields = {key: value for key, value in _FIELD_RE.findall(head)}
        entries.append(Entry(match.group(1), fields, adapted.strip()))
    return entries


def render_entry(source: str, fields: dict[str, str], adapted: str) -> str:
    """Render one attribution entry as markdown."""
    order = ("upstream-name", "authors", "license", "retrieved", "commit")
    keys = [k for k in order if fields.get(k)] + sorted(k for k in fields if k not in order and fields[k])
    lines = [f"## {source}", "", *(f"- {key}: {fields[key]}" for key in keys), "", "### What was adapted", "",
             adapted.strip()]
    return "\n".join(lines) + "\n"


def render_file(entries: list[str]) -> str:
    """Render a whole ATTRIBUTION.md from already-rendered entries."""
    return "# Attribution\n\n" + "\n".join(entries)


def load_entries(skill: Skill) -> list[Entry] | None:
    """Entries of a skill's ATTRIBUTION.md, or None when the file is absent."""
    path = skill.path / ATTRIBUTION_FILE
    return parse_entries(path.read_text(encoding="utf-8", errors="replace")) if path.is_file() else None


def entry_problems(entry: Entry) -> list[str]:
    """Reasons a single entry does not meet the attribution policy."""
    found = []
    for key in REQUIRED_FIELDS:
        if not entry.fields.get(key) or PLACEHOLDER in entry.fields[key]:
            found.append(f"'{key}' is missing")
    if entry.license.lower() in UNKNOWN_LICENSES and "'license' is missing" not in found:
        found.append("license is unknown; material without a license cannot be adapted")
    retrieved = entry.fields.get("retrieved", "")
    if retrieved:
        try:
            datetime.date.fromisoformat(retrieved)
        except ValueError:
            found.append(f"'retrieved' must be an ISO date, got {retrieved!r}")
    meaningful = [ln for ln in entry.adapted.splitlines() if ln.strip(" -*\t")]
    if not meaningful or PLACEHOLDER in entry.adapted:
        found.append("'What was adapted' must describe the changes (no TODO left)")
    return found


def check(corpus: Corpus) -> list[Problem]:
    """Check every skill against the attribution policy and the top-level index."""
    problems: list[Problem] = []
    notice = {name.lower() for name in corpus.config.get("attribution", "notice_licenses")}
    for skill in corpus.skills:
        where = f"{skill.rel}/{ATTRIBUTION_FILE}"
        entries = load_entries(skill)
        if skill.origin != "adapted":
            if entries is not None:
                problems.append(Problem("error", "attribution", where,
                                        "file exists but metadata.origin is not 'adapted'"))
            continue
        if entries is None:
            problems.append(Problem("error", "attribution", where, "adapted skill has no ATTRIBUTION.md"))
            continue
        if not entries:
            problems.append(Problem("error", "attribution", where, "no '## <source>' entry found"))
        for entry in entries:
            for message in entry_problems(entry):
                problems.append(Problem("error", "attribution", where, f"{entry.source}: {message}"))
            if entry.license.lower() in notice:
                upstream = skill.path / LICENSE_UPSTREAM
                if not upstream.is_file() or not upstream.read_text(encoding="utf-8").strip():
                    problems.append(Problem(
                        "error", "attribution", where,
                        f"{entry.license} requires its notice to travel with the copy; add {LICENSE_UPSTREAM}"))

    index_path = corpus.root / ATTRIBUTION_FILE
    if not index_path.is_file():
        problems.append(Problem("error", "attribution", ATTRIBUTION_FILE, "top-level policy file is missing"))
    else:
        current = read_index(index_path.read_text(encoding="utf-8"))
        if current is None:
            problems.append(Problem("error", "attribution", ATTRIBUTION_FILE,
                                    f"index markers {INDEX_START} / {INDEX_END} not found"))
        elif current.strip() != render_index(corpus).strip():
            problems.append(Problem("error", "attribution", ATTRIBUTION_FILE,
                                    "index is out of date; run: skills_cli.py attribution --write"))
    return problems


def render_index(corpus: Corpus) -> str:
    """Markdown table of every adapted skill of the root checkout and its sources.

    Overlay skills are left out: an overlay can be private, and the index is
    published with the root.
    """
    rows = []
    for skill in sorted(corpus.skills, key=lambda s: s.name):
        if skill.origin != "adapted" or not corpus.in_root(skill):
            continue
        for entry in load_entries(skill) or []:
            source = f"<{entry.source}>" if re.match(r"https?://", entry.source) else f"`{entry.source}`"
            authors, retrieved = entry.fields.get("authors", ""), entry.fields.get("retrieved", "")
            rows.append(f"| [`{skill.name}`]({skill.rel}/{ATTRIBUTION_FILE}) | {source} "
                        f"| {authors} | {entry.license} | {retrieved} |")
    if not rows:
        return "No adapted skills yet."
    return "\n".join(["| Skill | Source | Authors | License | Retrieved |", "| --- | --- | --- | --- | --- |", *rows])


def read_index(text: str) -> str | None:
    """Return the contents between the markers, or None for an invalid index."""
    start, end = text.find(INDEX_START), text.find(INDEX_END)
    if start < 0 or end < start:
        return None
    return text[start + len(INDEX_START): end]


def with_index(corpus: Corpus, text: str) -> str:
    """Replace the index block while preserving the surrounding policy."""
    if read_index(text) is None:
        raise ValueError(f"{ATTRIBUTION_FILE}: index markers not found")
    start = text.find(INDEX_START) + len(INDEX_START)
    return f"{text[:start]}\n{render_index(corpus)}\n{text[text.find(INDEX_END):]}"


def write_index(corpus: Corpus) -> bool:
    """Regenerate the index in the top-level ATTRIBUTION.md. Returns True if it changed."""
    path = corpus.root / ATTRIBUTION_FILE
    if not path.is_file():
        raise SystemExit(f"{ATTRIBUTION_FILE}: top-level policy file is missing")
    text = path.read_text(encoding="utf-8")
    try:
        updated = with_index(corpus, text)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    if updated == text:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_from_args(args)
    if args.write:
        print("ATTRIBUTION.md index updated" if write_index(corpus) else "ATTRIBUTION.md index already current")
    problems = check(corpus)
    if problems:
        print(skilllib.format_problems(problems), file=sys.stderr)
        return 1
    adapted = sum(1 for s in corpus.skills if s.origin == "adapted")
    print(f"attribution ok: {adapted} adapted, {len(corpus.skills) - adapted} original")
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "check attribution of adapted skills, or regenerate the index"
    parser = sub.add_parser("attribution", help=helptext, description=helptext)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="verify the policy (the default)")
    group.add_argument("--write", action="store_true", help="regenerate the index in ATTRIBUTION.md, then check")
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="attribution"))
