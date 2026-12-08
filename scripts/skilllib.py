"""Core model for the skills corpus.

Everything else in scripts/ builds on this module: the strict frontmatter
parser, skill discovery, corpus validation, and addendum composition.
Standard library only, Python 3.11+.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from dataclasses import replace as _replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

TIERS = ("routers", "atomic", "niche")
SHARED_DIR = "_shared"
SKILL_FILE = "SKILL.md"
ADDENDA_DIR = "addenda"
OPENAI_YAML = "agents/openai.yaml"
ATTRIBUTION_FILE = "ATTRIBUTION.md"

NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_NAME_CHARS = 64

# Frontmatter keys every harness tolerates, then keys only some harnesses read.
PORTABLE_KEYS = ("name", "description", "license", "compatibility", "allowed-tools", "metadata")
HARNESS_KEYS = ("disable-model-invocation", "argument-hint")
KEY_ORDER = ("name", "description", "license", "compatibility", "allowed-tools",
             "argument-hint", "disable-model-invocation", "metadata")
ORIGINS = ("original", "adapted")
# CLAUDE.md, AGENTS.md and GEMINI.md are loaded by harnesses as instructions
# wherever they appear, and macOS and Windows do not distinguish case.
RESERVED_ADDENDUM_STEMS = ("claude", "agents", "gemini")

DEFAULT_CONFIG: dict = {
    "corpus": {
        "max_routers": 6,
        "description_min_chars": 40,
        "description_max_chars": 1024,
        "max_body_lines": 400,
        "max_keywords": 12,
    },
    "niche": {"name_patterns": []},
    "route": {"weights": {"name": 8.0, "description": 4.0, "tags": 3.0, "keywords": 4.0, "body": 1.0}},
    "audit": {"trigger_threshold": 0.45, "body_threshold": 0.6},
    "evals": {
        "min_cases_per_skill": 2,
        "router_hit1_min": 0.9,
        "skill_hit1_min": 0.7,
        "skill_hit3_min": 0.9,
    },
    "retune": {"stale_days": 180, "min_cases": 20},
    "attribution": {"notice_licenses": ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"]},
}


# --------------------------------------------------------------------------
# Frontmatter: a strict, portable YAML subset
# --------------------------------------------------------------------------


class FrontmatterError(ValueError):
    """Raised when frontmatter is missing, malformed, or not portable."""

    def __init__(self, message: str, line: int | None = None):
        self.line = line
        super().__init__(f"line {line}: {message}" if line else message)


_KEY_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_./-]*):(?:[ \t]+(.*))?$")
_PLAIN_SAFE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.,/()+'-]*")
_RESERVED_PLAIN = {"true", "false", "null", "yes", "no", "on", "off", "~"}
_INDICATORS = "&*!%@|>" + chr(96)


def split_frontmatter(text: str) -> tuple[str, str]:
    """Split a markdown document into (raw frontmatter, body).

    Raises FrontmatterError when the document does not start with a
    '---' fenced block.
    """
    text = text.removeprefix("﻿").replace("\r\n", "\n")
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        raise FrontmatterError("file must start with a '---' frontmatter fence", 1)
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1:]).lstrip("\n")
    raise FrontmatterError("frontmatter fence is never closed", 1)


def parse_frontmatter(raw: str, *, strict: bool = True) -> dict:
    """Parse the YAML subset used in skill frontmatter.

    Supported: 'key: value' scalars, single- and double-quoted strings,
    'true'/'false', inline lists '[a, b]', block lists, nested mappings,
    block scalars ('|', '>'), and indented continuation lines.

    With strict=True, plain scalars that a real YAML parser would reject or
    silently truncate (': ' or ' #' inside the value, a leading indicator
    character) raise FrontmatterError. Harnesses disagree on how forgiving
    their YAML loaders are, so the corpus only accepts the unambiguous form.
    strict=False is for ingesting third-party files before normalising them.
    """
    return _parse_mapping(raw.split("\n"), strict, 2)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _take_indented(lines: list[str], i: int) -> tuple[list[str], int]:
    """Collect the indented (or blank) lines following position i."""
    start = i
    while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
        i += 1
    block = lines[start:i]
    while block and not block[-1].strip():
        block.pop()
    return block, start + len(block)


def _dedent(block: list[str]) -> list[str]:
    width = min((_indent(ln) for ln in block if ln.strip()), default=0)
    return [ln[width:] if ln.strip() else "" for ln in block]


def _parse_mapping(lines: list[str], strict: bool, base: int) -> dict:
    out: dict = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        lineno = base + i
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if "\t" in line[: len(line) - len(line.lstrip())]:
            raise FrontmatterError("tabs are not allowed for indentation", lineno)
        if line[0] == " ":
            raise FrontmatterError("unexpected indentation", lineno)
        match = _KEY_RE.match(line.rstrip())
        if not match:
            raise FrontmatterError(f"expected 'key: value', got {line.strip()!r}", lineno)
        key, rest = match.group(1), (match.group(2) or "").strip()
        if key in out:
            raise FrontmatterError(f"duplicate key {key!r}", lineno)
        i += 1
        if rest == "":
            block, i = _take_indented(lines, i)
            out[key] = _parse_block(_dedent(block), strict, lineno + 1)
        elif rest[0] in "|>":
            if not re.fullmatch(r"[|>][+-]?", rest):
                raise FrontmatterError(f"unsupported block scalar header {rest!r}", lineno)
            block, i = _take_indented(lines, i)
            out[key] = _block_scalar(rest[0], _dedent(block))
        else:
            if rest[0] not in "\"'[{":
                block, i = _take_indented(lines, i)
                continuation = [ln.strip() for ln in block if ln.strip()]
                if continuation:
                    rest = " ".join([rest, *continuation])
            out[key] = _scalar(rest, strict, lineno)
    return out


def _parse_block(block: list[str], strict: bool, base: int):
    content = [ln for ln in block if ln.strip() and not ln.lstrip().startswith("#")]
    if not content:
        return None
    if content[0].startswith("- ") or content[0] == "-":
        items = []
        for offset, line in enumerate(block):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith("- "):
                raise FrontmatterError("lists may only contain scalar items", base + offset)
            items.append(_scalar(line[2:].strip(), strict, base + offset))
        return items
    return _parse_mapping(block, strict, base)


def _block_scalar(style: str, block: list[str]) -> str:
    if style == "|":
        return "\n".join(block).strip("\n")
    paragraphs: list[str] = []
    current: list[str] = []
    for line in block:
        if line.strip():
            current.append(line.strip())
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return "\n".join(paragraphs)


def _scalar(text: str, strict: bool, lineno: int):
    if text.startswith('"'):
        if len(text) < 2 or not text.endswith('"'):
            raise FrontmatterError("unterminated double-quoted string", lineno)
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise FrontmatterError(f"bad double-quoted string: {exc.msg}", lineno) from exc
    if text.startswith("'"):
        if len(text) < 2 or not text.endswith("'"):
            raise FrontmatterError("unterminated single-quoted string", lineno)
        inner = text[1:-1]
        if "'" in inner.replace("''", ""):
            raise FrontmatterError("unescaped quote in single-quoted string", lineno)
        return inner.replace("''", "'")
    if text.startswith("["):
        if not text.endswith("]"):
            raise FrontmatterError("unterminated inline list", lineno)
        return [_scalar(item, strict, lineno) for item in _split_inline(text[1:-1])]
    if text.startswith("{"):
        if strict:
            raise FrontmatterError("inline mappings are not supported; use a nested block", lineno)
        return text
    lowered = text.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    if lowered in ("null", "~"):
        return None
    if strict:
        if ": " in text or text.endswith(":"):
            raise FrontmatterError(
                "plain value contains ': ', which strict YAML loaders reject; wrap it in double quotes",
                lineno,
            )
        if " #" in text:
            raise FrontmatterError(
                "plain value contains ' #', which YAML reads as a comment; wrap it in double quotes",
                lineno,
            )
        if text[0] in _INDICATORS:
            raise FrontmatterError(
                f"plain value starts with the YAML indicator {text[0]!r}; wrap it in double quotes",
                lineno,
            )
    return text


def _split_inline(inner: str) -> list[str]:
    items: list[str] = []
    current = ""
    quote = ""
    for char in inner:
        if quote:
            current += char
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
            current += char
        elif char == ",":
            items.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        items.append(current.strip())
    return [item for item in items if item]


def _emit_scalar(value, *, in_list: bool = False) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    if value is None:
        return '""'
    text = str(value)
    plain = (
        _PLAIN_SAFE_RE.fullmatch(text)
        and text.lower() not in _RESERVED_PLAIN
        and not text.endswith(" ")
        and not re.fullmatch(r"[0-9.+-]+", text)
        and not (in_list and "," in text)
    )
    return text if plain else json.dumps(text, ensure_ascii=False)


def dump_frontmatter(data: dict) -> str:
    """Serialise a frontmatter mapping in canonical key order, without fences."""
    ordered = [k for k in KEY_ORDER if k in data] + sorted(k for k in data if k not in KEY_ORDER)
    return "\n".join(_emit_mapping({k: data[k] for k in ordered}, 0))


def _emit_mapping(data: dict, depth: int) -> list[str]:
    pad = "  " * depth
    lines: list[str] = []
    for key, value in data.items():
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            lines.extend(_emit_mapping(value, depth + 1))
        elif isinstance(value, list):
            lines.append(f"{pad}{key}: [{', '.join(_emit_scalar(v, in_list=True) for v in value)}]")
        else:
            lines.append(f"{pad}{key}: {_emit_scalar(value)}")
    return lines


def render_skill(frontmatter: dict, body: str) -> str:
    """Render a full SKILL.md document from frontmatter and body."""
    return f"---\n{dump_frontmatter(frontmatter)}\n---\n\n{body.strip()}\n"


# --------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Problem:
    level: str  # "error" | "warning"
    code: str
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.level}[{self.code}] {self.where}: {self.message}"


@dataclass(frozen=True)
class Addendum:
    harness: str
    position: str  # "append" | "prepend"
    text: str
    source: str  # repo-relative path


@dataclass(frozen=True)
class Harness:
    id: str
    name: str
    hide: str  # "frontmatter" | "openai-yaml" | "nest"
    invoke: str
    skills_dirs: tuple[str, ...] = ()
    docs: str = ""
    notes: str = ""


@dataclass(frozen=True)
class Skill:
    name: str
    tier: str
    path: Path  # skill directory
    rel: str  # repo-relative directory, posix style
    frontmatter: dict
    body: str
    addenda: dict[str, Addendum] = field(default_factory=dict)

    @property
    def description(self) -> str:
        value = self.frontmatter.get("description")
        return value if isinstance(value, str) else ""

    @property
    def metadata(self) -> dict:
        value = self.frontmatter.get("metadata")
        return value if isinstance(value, dict) else {}

    def _csv(self, key: str) -> list[str]:
        value = self.metadata.get(key)
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return []

    @property
    def tags(self) -> list[str]:
        return self._csv("tags")

    @property
    def keywords(self) -> list[str]:
        """Words users say for this job that the description does not contain.

        Indexed for routing; never shown to a model, which sees only the description.
        """
        return self._csv("keywords")

    @property
    def routes(self) -> list[str]:
        return self._csv("routes")

    @property
    def requires_cli(self) -> list[str]:
        return self._csv("requires-cli")

    @property
    def explicit_only(self) -> bool:
        """metadata.invocation: explicit keeps a skill hidden even when its CLI is on PATH."""
        return self.metadata.get("invocation") == "explicit"

    @property
    def origin(self) -> str:
        value = self.metadata.get("origin")
        return value if isinstance(value, str) else ""

    @property
    def is_router(self) -> bool:
        return self.tier == "routers"

    @property
    def is_niche(self) -> bool:
        return self.tier == "niche"

    @property
    def hidden(self) -> bool:
        return self.frontmatter.get("disable-model-invocation") is True

    @property
    def harness_notes(self) -> str:
        return "\n\n".join(f"[{a.harness}] {a.text}" for a in self.addenda.values())


class Config:
    """Merged view of skills.toml over DEFAULT_CONFIG, plus harnesses.toml."""

    def __init__(self, data: dict | None = None, harnesses: dict[str, Harness] | None = None):
        self.data = _deep_merge(DEFAULT_CONFIG, data or {})
        self.harnesses = harnesses or {}

    def get(self, section: str, key: str):
        return self.data[section][key]

    def section(self, section: str) -> dict:
        return self.data[section]


def _deep_merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


@dataclass
class Corpus:
    root: Path
    config: Config
    skills: list[Skill] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)  # found while loading
    shared_addenda: dict[tuple[str, str], Addendum] = field(default_factory=dict)
    overlays: tuple[Path, ...] = ()  # extra checkouts whose skills are layered on root

    @property
    def skills_dir(self) -> Path:
        return self.root / "skills"

    @property
    def roots(self) -> tuple[Path, ...]:
        return (self.root, *self.overlays)

    def label(self, base: Path) -> str:
        """Prefix that tells an overlay's paths apart from the root's in reports."""
        return "" if base == self.root else f"{base.name}:"

    def in_root(self, skill: Skill) -> bool:
        """True for a skill of the root checkout, False for one from an overlay."""
        path = skill.path.resolve()
        return path.is_relative_to(self.root) and not any(path.is_relative_to(o) for o in self.overlays)

    def get(self, name: str) -> Skill | None:
        return next((s for s in self.skills if s.name == name), None)

    def by_tier(self, tier: str) -> list[Skill]:
        return [s for s in self.skills if s.tier == tier]

    @property
    def general(self) -> list[Skill]:
        """Skills eligible for the general index: everything except niche."""
        return [s for s in self.skills if not s.is_niche]

    def routers_of(self, name: str) -> list[str]:
        return [r.name for r in self.by_tier("routers") if name in r.routes]


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------


def load_config(root: Path) -> Config:
    data: dict = {}
    path = root / "skills.toml"
    if path.is_file():
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    harnesses: dict[str, Harness] = {}
    hpath = root / "harnesses.toml"
    if hpath.is_file():
        for hid, raw in tomllib.loads(hpath.read_text(encoding="utf-8")).items():
            harnesses[hid] = Harness(
                id=hid,
                name=raw.get("name", hid),
                hide=raw.get("hide", "frontmatter"),
                invoke=raw.get("invoke", ""),
                skills_dirs=tuple(raw.get("skills_dirs", ())),
                docs=raw.get("docs", ""),
                notes=raw.get("notes", ""),
            )
    return Config(data, harnesses)


def load_addendum(path: Path, root: Path) -> Addendum:
    """Load addenda/<harness>.md. Optional frontmatter: 'position: prepend|append'."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    position = "append"
    if text.startswith("---\n"):
        raw, text = split_frontmatter(text)
        meta = parse_frontmatter(raw)
        unknown = set(meta) - {"position"}
        if unknown:
            raise FrontmatterError(f"unknown addendum keys: {', '.join(sorted(unknown))}")
        position = meta.get("position", "append")
        if position not in ("append", "prepend"):
            raise FrontmatterError("addendum position must be 'append' or 'prepend'")
    return Addendum(path.stem, position, text.strip(), path.relative_to(root).as_posix())


def load_skill(skill_dir: Path, tier: str, root: Path, *, strict: bool = True) -> Skill:
    """Load one skill directory. Raises FrontmatterError on malformed files."""
    text = (skill_dir / SKILL_FILE).read_text(encoding="utf-8")
    raw, body = split_frontmatter(text)
    frontmatter = parse_frontmatter(raw, strict=strict)
    addenda: dict[str, Addendum] = {}
    addenda_dir = skill_dir / ADDENDA_DIR
    if addenda_dir.is_dir():
        for path in sorted(addenda_dir.glob("*.md")):
            addenda[path.stem] = load_addendum(path, root)
    name = frontmatter.get("name")
    try:
        rel = skill_dir.relative_to(root).as_posix()
    except ValueError:
        rel = skill_dir.as_posix()
    return Skill(
        name=name if isinstance(name, str) and name else skill_dir.name,
        tier=tier,
        path=skill_dir,
        rel=rel,
        frontmatter=frontmatter,
        body=body,
        addenda=addenda,
    )


def load_corpus(root: Path | None = None, overlays: Iterable[Path] = ()) -> Corpus:
    """Discover every skill under <root>/skills/<tier>/<name>/SKILL.md.

    Each overlay is another checkout with the same skills/<tier>/ layout whose
    skills are added to the corpus, for example a private repository layered
    on the public one. Configuration and shared addenda come from root only.

    Malformed skills are recorded in corpus.problems rather than raised, so a
    single broken file never hides the rest of the report.
    """
    root = (root or REPO_ROOT).resolve()
    resolved = tuple(Path(o).expanduser().resolve() for o in overlays)
    corpus = Corpus(root=root, config=load_config(root), overlays=tuple(o for o in resolved if o != root))
    if not corpus.skills_dir.is_dir():
        corpus.problems.append(Problem("error", "layout", "skills", "skills/ directory not found"))
        return corpus
    for base in corpus.roots:
        if base != root and not (base / "skills").is_dir():
            corpus.problems.append(Problem("error", "layout", base.as_posix(), "overlay has no skills/ directory"))
            continue
        _load_tree(corpus, base)

    shared = corpus.skills_dir / SHARED_DIR / ADDENDA_DIR
    if shared.is_dir():
        for path in sorted(shared.glob("*/*.md")):
            tier = path.parent.name
            rel = path.relative_to(root).as_posix()
            if tier not in TIERS:
                corpus.problems.append(Problem("error", "addendum", rel, f"unknown tier {tier!r}"))
                continue
            try:
                corpus.shared_addenda[(tier, path.stem)] = load_addendum(path, root)
            except FrontmatterError as exc:
                corpus.problems.append(Problem("error", "addendum", rel, str(exc)))
    return corpus


def _load_tree(corpus: Corpus, base: Path) -> None:
    """Load the skills of one checkout (the root or an overlay) into the corpus."""
    skills_dir = base / "skills"
    label = corpus.label(base)
    known = set()
    for tier in TIERS:
        tier_dir = skills_dir / tier
        if not tier_dir.is_dir():
            continue
        for skill_dir in sorted(p for p in tier_dir.iterdir() if p.is_dir()):
            rel = label + skill_dir.relative_to(base).as_posix()
            skill_file = skill_dir / SKILL_FILE
            if not skill_file.is_file():
                corpus.problems.append(Problem("error", "layout", rel, f"missing {SKILL_FILE}"))
                continue
            known.add(skill_file.resolve())
            try:
                skill = load_skill(skill_dir, tier, base)
            except (FrontmatterError, UnicodeDecodeError) as exc:
                corpus.problems.append(Problem("error", "frontmatter", rel, str(exc)))
                continue
            corpus.skills.append(_replace(skill, rel=rel))

    for stray in sorted(skills_dir.rglob(SKILL_FILE)):
        if stray.resolve() not in known:
            corpus.problems.append(Problem(
                "error", "layout", label + stray.relative_to(base).as_posix(),
                "SKILL.md must live at skills/<routers|atomic|niche>/<name>/SKILL.md",
            ))


def fingerprint(root: Path, overlays: Iterable[Path] = ()) -> str:
    """Stable hash of every input the index depends on."""
    digest = hashlib.sha256()
    bases = (root, *overlays)
    for base in bases:
        paths = [root / "skills.toml", root / "harnesses.toml"] if base == root else []
        skills_dir = base / "skills"
        if skills_dir.is_dir():
            paths += [p for p in skills_dir.rglob("*") if p.is_file() and p.suffix in (".md", ".yaml", ".yml")]
        prefix = "" if base == root else f"{base.as_posix()}:"
        for path in sorted(paths):
            if path.is_file():
                digest.update((prefix + path.relative_to(base).as_posix()).encode())
                digest.update(b"\0")
                digest.update(path.read_bytes())
                digest.update(b"\0")
    return digest.hexdigest()


# --------------------------------------------------------------------------
# Composition
# --------------------------------------------------------------------------


def addenda_for(corpus: Corpus, skill: Skill, harness: str) -> list[Addendum]:
    """Addenda that apply to a skill on a harness: tier-wide first, then its own."""
    found = [corpus.shared_addenda.get((skill.tier, harness)), skill.addenda.get(harness)]
    return [a for a in found if a is not None]


def compose_body(corpus: Corpus, skill: Skill, harness: str | None) -> str:
    """Return the skill body as one harness sees it.

    harness=None (or a harness with no addenda) returns the base body.
    """
    before: list[str] = []
    after: list[str] = []
    for addendum in addenda_for(corpus, skill, harness) if harness else []:
        block = f"<!-- addendum: {addendum.source} -->\n{addendum.text}"
        (before if addendum.position == "prepend" else after).append(block)
    return "\n\n".join([*before, skill.body.strip(), *after]) + "\n"


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

_FENCE = chr(96) * 3
_TICK = chr(96)
_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
_CLAUDE_ONLY_RE = re.compile(r"\$ARGUMENTS\b|\$\{CLAUDE_[A-Z_]+\}")
_IMPLICIT_FALSE_RE = re.compile(
    r"^policy:[ \t]*\n(?:[ \t]+.*\n)*?[ \t]+allow_implicit_invocation:[ \t]*false[ \t]*$", re.M
)
_FENCED_RE = re.compile(rf"^{_FENCE}.*?^{_FENCE}[ \t]*$", re.S | re.M)
_INLINE_CODE_RE = re.compile(rf"{_TICK}[^{_TICK}\n]*{_TICK}")


def openai_yaml_hides(skill_dir: Path) -> bool:
    """True when agents/openai.yaml sets policy.allow_implicit_invocation: false."""
    path = skill_dir / OPENAI_YAML
    if not path.is_file():
        return False
    return bool(_IMPLICIT_FALSE_RE.search(path.read_text(encoding="utf-8").replace("\r\n", "\n") + "\n"))


def matches_niche_pattern(name: str, config: Config) -> str | None:
    for pattern in config.get("niche", "name_patterns"):
        if fnmatch.fnmatchcase(name, pattern):
            return pattern
    return None


def strip_code(markdown: str) -> str:
    """Remove fenced and inline code so prose checks do not trip on examples."""
    return _INLINE_CODE_RE.sub("", _FENCED_RE.sub("", markdown))


def validate(corpus: Corpus) -> list[Problem]:
    """Check every corpus invariant. Returns problems; never raises."""
    problems = list(corpus.problems)
    config = corpus.config

    def err(code: str, where: str, message: str) -> None:
        problems.append(Problem("error", code, where, message))

    def warn(code: str, where: str, message: str) -> None:
        problems.append(Problem("warning", code, where, message))

    seen: dict[str, str] = {}
    for skill in corpus.skills:
        if skill.name in seen:
            err("duplicate-name", skill.rel, f"name {skill.name!r} is already used by {seen[skill.name]}")
        seen.setdefault(skill.name, skill.rel)

    routers = corpus.by_tier("routers")
    max_routers = config.get("corpus", "max_routers")
    if len(routers) > max_routers:
        err("too-many-routers", "skills/routers",
            f"{len(routers)} routers exceed the limit of {max_routers}; the always-visible surface must stay small")

    routed: dict[str, list[str]] = {}
    for router in routers:
        for target in router.routes:
            routed.setdefault(target, []).append(router.name)

    for (_tier, harness), addendum in corpus.shared_addenda.items():
        _check_addendum(addendum, harness, config, err)

    for skill in corpus.skills:
        fm = skill.frontmatter
        where = skill.rel

        unknown = sorted(set(fm) - set(PORTABLE_KEYS) - set(HARNESS_KEYS))
        if unknown:
            err("unknown-key", where,
                f"unsupported frontmatter keys {unknown}; put custom fields under 'metadata'")

        name = fm.get("name")
        if not isinstance(name, str) or not name:
            err("name", where, "frontmatter 'name' is required")
        else:
            if name != skill.path.name:
                err("name", where, f"name {name!r} must equal the directory name {skill.path.name!r}")
            if not NAME_RE.match(name) or len(name) > MAX_NAME_CHARS:
                err("name", where,
                    f"name must be lowercase letters, digits and single hyphens, at most {MAX_NAME_CHARS} chars")

        description = fm.get("description")
        if not isinstance(description, str) or not description.strip():
            err("description", where, "frontmatter 'description' is required")
        else:
            length = len(description)
            if length > config.get("corpus", "description_max_chars"):
                err("description", where,
                    f"description is {length} chars; the limit is {config.get('corpus', 'description_max_chars')}")
            elif length < config.get("corpus", "description_min_chars"):
                warn("description", where,
                     f"description is only {length} chars; say what it does and when to use it")
            if "<" in description or ">" in description:
                err("description", where, "description must not contain angle brackets")
            if "\n" in description:
                err("description", where, "description must be a single line")

        metadata = fm.get("metadata")
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict):
            err("metadata", where, "'metadata' must be a mapping")
            metadata = {}
        for key, value in metadata.items():
            if not isinstance(value, str):
                err("metadata", where,
                    f"metadata.{key} must be a string (use a comma-separated string for lists)")
        max_keywords = config.get("corpus", "max_keywords")
        if len(skill.keywords) > max_keywords:
            err("keywords", where,
                f"{len(skill.keywords)} keywords exceed the limit of {max_keywords}; "
                "keep the ones users actually say and drop the rest")
        described = set(re.findall(r"[a-z0-9]+", f"{skill.name} {skill.description}".lower()))
        for keyword in skill.keywords:
            tokens = re.findall(r"[a-z0-9]+", keyword.lower())
            if tokens and all(token in described for token in tokens):
                warn("keywords", where,
                     f"keyword {keyword!r} only repeats the name or description; it adds nothing to routing")
        if skill.origin not in ORIGINS:
            err("origin", where, f"metadata.origin is required and must be one of {list(ORIGINS)}")

        if _CLAUDE_ONLY_RE.search(skill.body):
            err("harness-lock-in", where,
                "base SKILL.md uses Claude-only placeholders ($ARGUMENTS, ${CLAUDE_*}); "
                "say 'the invocation argument' or move the text to addenda/claude.md")
        if not skill.body.strip():
            err("body", where, "skill body is empty")
        body_lines = skill.body.count("\n") + 1
        if body_lines > config.get("corpus", "max_body_lines"):
            warn("body", where,
                 f"body is {body_lines} lines; move detail into references/ (progressive disclosure)")
        for target in _LINK_RE.findall(strip_code(skill.body)):
            if re.match(r"[a-z][a-z0-9+.-]*:|#", target, re.I):
                continue
            resolved = (skill.path / target.split("#", 1)[0]).resolve()
            if not resolved.is_relative_to(skill.path.resolve()):
                err("link", where,
                    f"link {target!r} leaves the skill directory; skills must be self-contained "
                    "(name sibling skills instead of linking to them)")
            elif not resolved.exists():
                err("link", where, f"link target {target!r} does not exist")

        for harness, addendum in skill.addenda.items():
            _check_addendum(addendum, harness, config, err)

        hides_codex = openai_yaml_hides(skill.path)
        if skill.is_router:
            if skill.hidden or hides_codex:
                err("router-hidden", where, "routers must stay model-invocable; remove the hide flags")
            if not skill.routes:
                err("routes", where, "routers must list their targets in metadata.routes")
            for target in skill.routes:
                found = corpus.get(target)
                if found is None:
                    err("routes", where, f"route {target!r} does not exist")
                elif found.tier != "atomic":
                    err("routes", where,
                        f"route {target!r} is in {found.tier}/; routers may only route to atomic skills")
                if f"{_TICK}{target}{_TICK}" not in skill.body:
                    err("routes", where,
                        f"route {target!r} is declared in metadata.routes but never named in the body")
        else:
            if not skill.hidden:
                err("not-hidden", where,
                    f"{skill.tier} skills must set 'disable-model-invocation: true'")
            if not hides_codex:
                err("not-hidden", where,
                    f"{skill.tier} skills need {OPENAI_YAML} with 'policy.allow_implicit_invocation: false'")
            if skill.routes:
                err("routes", where, "only routers may declare metadata.routes")

        if skill.tier == "atomic" and skill.name not in routed:
            err("orphan", where,
                "no router routes to this atomic skill, so nothing can discover it; "
                "add it to a router's metadata.routes or delete it")
        invocation = metadata.get("invocation")
        if invocation is not None and invocation != "explicit":
            err("metadata", where, "metadata.invocation accepts only 'explicit'")
        if skill.explicit_only and skill.is_router:
            err("metadata", where, "a router is always visible; metadata.invocation: explicit does not apply")
        if skill.is_niche:
            if not skill.requires_cli:
                err("requires-cli", where,
                    "niche skills must name the CLI they belong to in metadata.requires-cli")
        else:
            pattern = matches_niche_pattern(skill.name, config)
            if pattern:
                err("niche-leak", where,
                    f"name matches the niche pattern {pattern!r}; move it to skills/niche/")
            if skill.requires_cli:
                err("niche-leak", where,
                    "metadata.requires-cli marks a tool-adjacent skill; move it to skills/niche/")

    return problems


def _check_addendum(addendum: Addendum, harness: str, config: Config, err) -> None:
    if harness.lower() in RESERVED_ADDENDUM_STEMS:
        err("addendum", addendum.source,
            f"{harness}.md is read as an agent memory file on case-insensitive filesystems; "
            "name the file after the harness id (for example claude-code.md)")
    elif config.harnesses and harness not in config.harnesses:
        err("addendum", addendum.source,
            f"unknown harness {harness!r}; known: {sorted(config.harnesses)}")
    if not addendum.text:
        err("addendum", addendum.source, "addendum is empty")


OVERLAY_ENV = "SKILLS_OVERLAY"


def add_root_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, default=None,
                        help="repository root (default: the checkout containing this script)")
    parser.add_argument("--overlay", type=Path, action="append", default=None, metavar="DIR",
                        help=f"another checkout whose skills/ are layered on the root; repeatable "
                             f"(default: ${OVERLAY_ENV}, {os.pathsep}-separated)")


def overlays_from(args: argparse.Namespace) -> list[Path]:
    """Overlay checkouts named on the command line, else in $SKILLS_OVERLAY."""
    given = getattr(args, "overlay", None)
    if given is not None:
        return list(given)
    return [Path(p) for p in os.environ.get(OVERLAY_ENV, "").split(os.pathsep) if p.strip()]


def load_from_args(args: argparse.Namespace) -> Corpus:
    return load_corpus(args.root, overlays_from(args))


def run_standalone(register, argv: list[str] | None = None, *, default: str) -> int:
    """Run one module's subcommands directly, e.g. 'python3 scripts/route.py "query"'."""
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser()
    add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", required=True)
    register(sub)
    rest = argv[2:] if argv[:1] == ["--root"] else argv
    if not rest or (rest[0] not in sub.choices and rest[0] not in ("-h", "--help")):
        argv.insert(len(argv) - len(rest), default)
    args = parser.parse_args(argv)
    return args.func(args)


def errors(problems: list[Problem]) -> list[Problem]:
    return [p for p in problems if p.level == "error"]


def format_problems(problems: list[Problem]) -> str:
    ordered = sorted(problems, key=lambda p: (p.level != "error", p.where, p.code))
    return "\n".join(str(p) for p in ordered)
