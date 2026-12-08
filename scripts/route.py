"""Rank skills for a prompt with BM25 over the FTS5 index."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from dataclasses import asdict, dataclass

import index_skills
import skilllib

SURFACE_FIELDS = ("name", "description")

STOPWORDS = frozenset("""
a about after all also am an and any are as at be been before but by can could did do does
for from had has have how i if in into is it its just me my need of on or our out please
should so some than that the their them then there these this to up use using want was we
were what when which while who will with would you your
""".split())


@dataclass(frozen=True)
class Hit:
    name: str
    tier: str
    score: float  # higher is better
    description: str
    path: str
    view: str  # "base" or the harness id whose composed view matched
    routers: tuple[str, ...]  # routers that route to this skill


def query_terms(query: str) -> list[str]:
    """Lowercased, de-duplicated search terms with stopwords removed."""
    tokens = re.findall(r"[a-z0-9]+", query.lower())
    kept = [t for t in tokens if t not in STOPWORDS] or tokens
    return list(dict.fromkeys(kept))


def match_expression(terms: list[str], fields: list[str] | tuple[str, ...]) -> str:
    """Build an FTS5 MATCH expression over the given columns.

    Terms are quoted, so user input cannot inject FTS syntax.
    """
    ored = " OR ".join(f'"{term}"' for term in terms)
    return f"{{{' '.join(fields)}}} : ({ored})"


def route(
    conn: sqlite3.Connection,
    query: str,
    *,
    k: int = 5,
    niche: bool = False,
    routers_only: bool = False,
    tier: str | None = None,
    harness: str | None = None,
    surface_only: bool = False,
    weights: dict | None = None,
) -> list[Hit]:
    """Return the top-k skills for a query.

    niche=False searches the general index, which cannot contain niche skills.
    niche=True searches only the niche index: the two are never mixed.
    surface_only=True matches name and description alone, which is all a
    harness shows the model before a skill is loaded.
    harness also searches that harness's addenda, i.e. its composed view.
    """
    terms = query_terms(query)
    if not terms or k <= 0:
        return []
    table = "niche_fts" if niche else "general_fts"
    harnesses = index_skills.indexed_harnesses(conn)
    if harness and harness not in harnesses:
        raise ValueError(f"unknown harness {harness!r}; indexed: {harnesses}")
    w = {**skilllib.DEFAULT_CONFIG["route"]["weights"], **(weights or {})}

    fields = list(SURFACE_FIELDS if surface_only else index_skills.BASE_COLUMNS)
    if harness and not surface_only:
        fields.append(index_skills.notes_column(harness))
    # bm25() takes one weight per column, in schema order; notes weigh like body.
    # Parameter order follows the SQL text: bm25 weights, view probe, MATCH, tier.
    params: list = [w["name"], w["description"], w["tags"], w["body"], *(w["body"] for _ in harnesses),
                    harness or "", match_expression(terms, fields)]
    where = ""
    if routers_only:
        tier = "routers"
    if tier:
        where = f" AND {table}.tier = ?"
        params.append(tier)
    weight_slots = ", ".join("?" for _ in range(4 + len(harnesses)))
    rows = conn.execute(
        f"""
        SELECT {table}.name, {table}.tier, bm25({table}, {weight_slots}) AS rank,
               skills.description, skills.path,
               EXISTS (SELECT 1 FROM views WHERE views.name = {table}.name AND views.harness = ?)
        FROM {table} JOIN skills ON skills.name = {table}.name
        WHERE {table} MATCH ?{where}
        """,
        params,
    ).fetchall()

    # BM25 gives near-zero weight to terms most documents share, which in a
    # small corpus produces ties. Break them by how many query terms the
    # visible surface (name + description) covers, then by name.
    def surface_cover(row) -> int:
        surface = set(query_terms(f"{row[0]} {row[3]}"))
        return sum(1 for term in terms if term in surface or any(s.startswith(term) for s in surface))

    ranked = sorted(rows, key=lambda r: (round(r[2], 6), -surface_cover(r), r[0]))[:k]
    routers = _router_map(conn)
    return [
        Hit(name=r[0], tier=r[1], score=round(-r[2], 4), description=r[3], path=r[4],
            view=harness if (harness and r[5]) else index_skills.BASE,
            routers=tuple(routers.get(r[0], ())))
        for r in ranked
    ]


def _router_map(conn: sqlite3.Connection) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for name, routes in conn.execute("SELECT name, routes FROM skills WHERE is_router = 1 ORDER BY name"):
        for target in filter(None, (part.strip() for part in routes.split(","))):
            mapping.setdefault(target, []).append(name)
    return mapping


def format_hits(hits: list[Hit]) -> str:
    if not hits:
        return "no matching skill"
    width = max(len(h.name) for h in hits)
    lines = []
    for rank, hit in enumerate(hits, 1):
        via = f"  (via {', '.join(hit.routers)})" if hit.routers else ""
        summary = hit.description if len(hit.description) <= 88 else hit.description[:85].rstrip() + "..."
        lines.append(f"{rank:>2}  {hit.score:>7.2f}  {hit.tier:<7}  {hit.name:<{width}}  {summary}{via}")
        lines.append(f"{'':>2}  {'':>7}  {'':<7}  {hit.path}/SKILL.md")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_corpus(args.root)
    if args.harness and args.harness not in corpus.config.harnesses:
        raise SystemExit(f"unknown harness {args.harness!r}; known: {sorted(corpus.config.harnesses)}")
    conn = index_skills.open_index(corpus, args.db)
    hits = route(
        conn, " ".join(args.query), k=args.k, niche=args.niche, routers_only=args.routers_only,
        tier=args.tier, harness=args.harness, surface_only=args.surface_only,
        weights=corpus.config.get("route", "weights"),
    )
    if args.json:
        print(json.dumps([asdict(h) for h in hits], indent=2))
    else:
        print(format_hits(hits))
    return 0 if hits else 1


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "rank skills for a prompt (BM25); niche skills only with --niche"
    parser = sub.add_parser("route", help=helptext, description=helptext)
    parser.add_argument("query", nargs="+", help="the prompt or task to route")
    parser.add_argument("-k", type=int, default=5, help="number of results (default: 5)")
    parser.add_argument("--niche", action="store_true",
                        help="search the on-demand niche index instead of the general one")
    parser.add_argument("--routers-only", action="store_true", help="rank routers only")
    parser.add_argument("--tier", choices=skilllib.TIERS, help="restrict to one tier")
    parser.add_argument("--harness", help="rank the view composed for this harness")
    parser.add_argument("--surface-only", action="store_true",
                        help="match name and description only, as a harness does before loading a skill")
    parser.add_argument("--db", type=skilllib.Path, help="database path (default: data/skills.db)")
    parser.add_argument("--json", action="store_true", help="print results as JSON")
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="route"))
