"""Compose the corpus into the view one harness loads.

The base skills are usable as written. Composing adds what the base cannot
carry: harness addenda, the hide strategy for harnesses without a hide flag,
and the on-demand rule for niche skills.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import skilllib
from skilllib import ADDENDA_DIR, OPENAI_YAML, SKILL_FILE, Corpus, Harness, Skill

MANIFEST = ".skills-compose.json"
HIDDEN_DIR = "_hidden"
_DEST_RE = re.compile(rf"(?:{HIDDEN_DIR}/)?[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class Placement:
    skill: Skill
    dest: str  # directory relative to the output root
    visible: bool  # model-invocable in this harness
    reason: str


def plan(corpus: Corpus, harness: Harness, with_niche: set[str], which=shutil.which) -> list[Placement]:
    """Decide where each skill goes for a harness, and which niche skills are left out.

    Routers are visible. Atomic skills are hidden. A niche skill is composed
    only when one of its CLIs is on PATH (then it is visible) or when it is
    requested by name (then it stays hidden unless its CLI is present).
    """
    placements = []
    for skill in sorted(corpus.skills, key=lambda s: (skilllib.TIERS.index(s.tier), s.name)):
        if skill.is_router:
            placements.append(Placement(skill, skill.name, True, "router"))
            continue
        visible = False
        reason = "atomic, hidden"
        if skill.is_niche:
            present = [cli for cli in skill.requires_cli if which(cli)]
            if present and skill.explicit_only:
                reason = f"niche, {present[0]} is on PATH, explicit invocation only"
            elif present:
                visible, reason = True, f"niche, {present[0]} is on PATH"
            elif skill.name in with_niche:
                reason = "niche, requested by name, hidden"
            else:
                continue
        nested = not visible and harness.hide == "nest"
        placements.append(Placement(skill, f"{HIDDEN_DIR}/{skill.name}" if nested else skill.name, visible, reason))
    return placements


def render(corpus: Corpus, placement: Placement, harness: Harness) -> dict[str, bytes]:
    """Files of one composed skill, keyed by path relative to its directory."""
    skill = placement.skill
    frontmatter = dict(skill.frontmatter)
    if placement.visible:
        frontmatter.pop("disable-model-invocation", None)
    document = skilllib.render_skill(frontmatter, skilllib.compose_body(corpus, skill, harness.id))
    files = {SKILL_FILE: document.encode()}
    for path in sorted(skill.path.rglob("*")):
        rel = path.relative_to(skill.path).as_posix()
        if path.is_symlink() or not path.is_file() or rel == SKILL_FILE or rel.startswith(f"{ADDENDA_DIR}/"):
            continue
        data = path.read_bytes()
        if rel == OPENAI_YAML and placement.visible:
            data = re.sub(rb"(allow_implicit_invocation:[ \t]*)false", rb"\1true", data)
        files[rel] = data
    return files


def compose(corpus: Corpus, harness: Harness, out: Path, with_niche: set[str], *,
            force: bool = False, dry_run: bool = False) -> list[Placement]:
    """Write the composed view into 'out'. Returns what was placed.

    Only directories recorded in the manifest of a previous run are replaced
    or removed. Anything else already in 'out' stops the run unless force.
    """
    placements = plan(corpus, harness, with_niche)
    previous = _read_manifest(out)
    conflicts = [p.dest for p in placements if (out / p.dest).exists() and p.dest not in previous]
    if conflicts and not force:
        raise SystemExit(
            f"refusing to overwrite directories this tool did not create in {out}: {', '.join(conflicts)}\n"
            "pass --force to replace them, or choose another --out"
        )
    if dry_run:
        return placements
    out.mkdir(parents=True, exist_ok=True)
    for stale in sorted(set(previous) - {p.dest for p in placements}):
        shutil.rmtree(out / stale, ignore_errors=True)
    for placement in placements:
        target = out / placement.dest
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.exists():
            shutil.rmtree(target)
        for rel, data in render(corpus, placement, harness).items():
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            source = placement.skill.path / rel
            if source.is_file() and source.stat().st_mode & 0o111:
                path.chmod(path.stat().st_mode | 0o755)
    manifest = {"harness": harness.id, "fingerprint": skilllib.fingerprint(corpus.root, corpus.overlays),
                "skills": sorted(p.dest for p in placements)}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return placements


def _read_manifest(out: Path) -> list[str]:
    path = out / MANIFEST
    if not path.is_file():
        return []
    try:
        entries = json.loads(path.read_text(encoding="utf-8")).get("skills", [])
    except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
        return []
    # The manifest decides what gets deleted, so accept only the shapes this tool writes.
    return [e for e in entries if isinstance(e, str) and _DEST_RE.fullmatch(e)]


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_from_args(args)
    harness = corpus.config.harnesses.get(args.harness)
    if harness is None:
        raise SystemExit(f"unknown harness {args.harness!r}; known: {sorted(corpus.config.harnesses)}")
    failed = skilllib.errors(skilllib.validate(corpus))
    if failed:
        print(skilllib.format_problems(failed), file=sys.stderr)
        print("compose aborted: the corpus does not pass the lint", file=sys.stderr)
        return 1
    unknown = sorted(set(args.with_niche) - {s.name for s in corpus.by_tier("niche")})
    if unknown:
        raise SystemExit(f"--with-niche: not a niche skill: {', '.join(unknown)}")
    out = args.out.expanduser()
    placements = compose(corpus, harness, out, set(args.with_niche), force=args.force, dry_run=args.dry_run)
    skipped = sorted({s.name for s in corpus.by_tier("niche")} - {p.skill.name for p in placements})
    if args.json:
        print(json.dumps({
            "harness": harness.id, "out": str(out), "dry_run": args.dry_run,
            "fingerprint": skilllib.fingerprint(corpus.root, corpus.overlays),
            "placed": [{"name": p.skill.name, "tier": p.skill.tier, "dest": p.dest, "visible": p.visible,
                        "reason": p.reason} for p in placements],
            "skipped_niche": skipped,
        }, indent=2))
        return 0
    width = max((len(p.skill.name) for p in placements), default=0)
    for p in placements:
        print(f"{'visible' if p.visible else 'hidden ':<7}  {p.skill.name:<{width}}  {p.dest}/  ({p.reason})")
    for name in skipped:
        print(f"skipped  {name:<{width}}  (niche; its CLI is not on PATH; add --with-niche {name})")
    verb = "would compose" if args.dry_run else "composed"
    visible = sum(1 for p in placements if p.visible)
    print(f"{verb} {len(placements)} skills for {harness.name} into {out} "
          f"({visible} visible to the model, {len(placements) - visible} hidden)")
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "write the corpus as one harness loads it: addenda applied, hidden skills placed, niche on demand"
    parser = sub.add_parser("compose", help=helptext, description=helptext)
    parser.add_argument("--harness", required=True, help="harness id from harnesses.toml")
    parser.add_argument("--out", required=True, type=Path, help="output directory, e.g. dist/claude")
    parser.add_argument("--with-niche", nargs="+", default=[], metavar="NAME",
                        help="also compose these niche skills when their CLI is not on PATH")
    parser.add_argument("--dry-run", action="store_true", help="print the plan; write nothing")
    parser.add_argument("--force", action="store_true",
                        help="replace directories in --out that this tool did not create")
    parser.add_argument("--json", action="store_true", help="print the plan as JSON")
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="compose"))
