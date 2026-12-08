"""Rank skills for a prompt: FTS5 finds candidates, surface coverage orders them, BM25 breaks ties."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from dataclasses import asdict, dataclass, replace

import index_skills
import semantic
import skilllib
from terms import STOPWORDS, tokenize

SURFACE_FIELDS = ("name", "description")


@dataclass(frozen=True)
class Hit:
    name: str
    tier: str
    score: float  # BM25, higher is better
    coverage: int  # distinct prompt terms found in the name, description, tags, or keywords
    description: str
    path: str
    view: str  # "base" or the harness id whose composed view matched
    routers: tuple[str, ...]  # routers that route to this skill
    semantic_score: float | None = None


def _embedding_hits(
    conn: sqlite3.Connection,
    query: str,
    lexical: list[Hit],
    *,
    niche: bool,
    tier: str | None,
    harness: str | None,
    surface_only: bool,
    routers: dict[str, list[str]],
    embed: semantic.Embed,
    min_score: float,
) -> list[Hit]:
    rows = conn.execute(
        """
        SELECT skills.name, skills.tier, skills.description, skills.path, skills.tags, skills.keywords,
               COALESCE(views.body, skills.body), views.name IS NOT NULL
        FROM skills LEFT JOIN views ON views.name = skills.name AND views.harness = ?
        WHERE skills.is_niche = ? AND skills.tier = COALESCE(?, skills.tier)
        ORDER BY skills.name
        """,
        (harness, niche, tier),
    ).fetchall()
    if not rows:
        return lexical
    surfaces = [f"{name} {description}" if surface_only else f"{name} {description} {tags} {keywords}"
                for name, _, description, _, tags, keywords, _, _ in rows]
    texts = surfaces if surface_only else [f"{surface}\n{row[6]}" for surface, row in zip(surfaces, rows, strict=True)]
    prompt, *candidates = embed([query, *texts])
    existing = {hit.name: hit for hit in lexical}
    wanted = set(tokenize(query))
    hits = []
    for row, surface, vector in zip(rows, surfaces, candidates, strict=True):
        score = semantic.cosine(prompt, vector)
        if score < min_score:
            continue
        name, tier, description, path, *_ = row
        hit = existing.get(name) or Hit(
            name, tier, 0.0, len(wanted & set(tokenize(surface))), description, path,
            harness if harness and row[7] else index_skills.BASE, tuple(routers.get(name, ())),
        )
        hits.append(replace(hit, semantic_score=round(score, 4)))
    hits.sort(key=lambda hit: (-(hit.semantic_score or 0.0), -hit.coverage, -hit.score, hit.name))
    semantic_names = {hit.name for hit in hits}
    return [*hits, *(hit for hit in lexical if hit.name not in semantic_names)]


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
    embed: semantic.Embed | None = None,
    semantic_min_score: float = semantic.MIN_SCORE,
) -> list[Hit]:
    """Return the top-k skills for a query.

    niche=False searches the general index, which cannot contain niche skills.
    niche=True searches only the niche index: the two are never mixed.
    surface_only=True matches name and description alone, which is all a
    harness shows the model before a skill is loaded (keywords are excluded).
    harness also searches that harness's addenda, i.e. its composed view.
    If provided, embed helps when no lexical hit covers half the prompt terms.
    """
    terms = query_terms(query)
    if k <= 0 or (not terms and (embed is None or not any(c.isalnum() for c in query))):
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
    params: list = [w["name"], w["description"], w["tags"], w["keywords"], w["body"],
                    *(w["body"] for _ in harnesses),
                    harness or "", match_expression(terms, fields)]
    where = ""
    if routers_only:
        tier = "routers"
    if tier:
        where = f" AND {table}.tier = ?"
        params.append(tier)
    weight_slots = ", ".join("?" for _ in range(len(index_skills.BASE_COLUMNS) + len(harnesses)))
    rows = conn.execute(
        f"""
        SELECT {table}.name, {table}.tier, bm25({table}, {weight_slots}) AS rank,
               skills.description, skills.path,
               EXISTS (SELECT 1 FROM views WHERE views.name = {table}.name AND views.harness = ?),
               skills.tags, skills.keywords
        FROM {table} JOIN skills ON skills.name = {table}.name
        WHERE {table} MATCH ?{where}
        """,
        params,
    ).fetchall() if terms else []

    wanted = set(tokenize(query))

    def coverage(row) -> tuple[int, int]:
        surface = f"{row[0]} {row[3]}" if surface_only else f"{row[0]} {row[3]} {row[6]} {row[7]}"
        return len(wanted & set(tokenize(surface))), len(wanted & set(tokenize(row[0])))

    # Coverage ranks first, then matches in the name, and BM25 breaks what is
    # left. In a corpus of a few dozen skills BM25 alone is unreliable: a word
    # several skills share (say "commit") gets almost no weight even in a
    # skill's name, while a long body wins on incidental words. Counting how
    # many of the prompt's terms a skill's short surface covers is stable at
    # any corpus size.
    scored = sorted(((*coverage(r), r) for r in rows),
                    key=lambda item: (-item[0], -item[1], round(item[2][2], 6), item[2][0]))
    weak = not scored or scored[0][0] * 2 < len(wanted)
    routers = _router_map(conn)
    hits = [
        Hit(name=r[0], tier=r[1], score=round(-r[2], 4), coverage=cover, description=r[3], path=r[4],
            view=harness if (harness and r[5]) else index_skills.BASE,
            routers=tuple(routers.get(r[0], ())))
        for cover, _in_name, r in (scored if embed is not None and weak else scored[:k])
    ]
    if embed is not None and weak:
        hits = _embedding_hits(conn, query, hits, niche=niche, tier=tier, harness=harness, surface_only=surface_only,
                               routers=routers, embed=embed, min_score=semantic_min_score)
    return hits[:k]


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
        embedding = f"  [embedding {hit.semantic_score:.3f}]" if hit.semantic_score is not None else ""
        summary = hit.description if len(hit.description) <= 88 else hit.description[:85].rstrip() + "..."
        lines.append(f"{rank:>2}  {hit.coverage:>2} {hit.score:>6.2f}  {hit.tier:<7}  "
                     f"{hit.name:<{width}}  {summary}{via}{embedding}")
        lines.append(f"{'':>2}  {'':>2} {'':>6}  {'':<7}  {hit.path}/SKILL.md")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_corpus(args.root)
    if args.harness and args.harness not in corpus.config.harnesses:
        raise SystemExit(f"unknown harness {args.harness!r}; known: {sorted(corpus.config.harnesses)}")
    conn = index_skills.open_index(corpus, args.db)
    try:
        hits = route(
            conn, " ".join(args.query), k=args.k, niche=args.niche, routers_only=args.routers_only,
            tier=args.tier, harness=args.harness, surface_only=args.surface_only,
            weights=corpus.config.get("route", "weights"),
            embed=semantic.embed if args.semantic else None, semantic_min_score=args.semantic_min_score,
        )
    except semantic.EmbeddingsError as exc:
        raise SystemExit(str(exc)) from None
    if args.json:
        print(json.dumps([{key: value for key, value in asdict(hit).items() if value is not None}
                          for hit in hits], indent=2))
    else:
        print(format_hits(hits))
    return 0 if hits else 1


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "rank skills for a prompt (term coverage, then BM25); niche skills only with --niche"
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
    semantic.add_arguments(parser)
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="route"))
