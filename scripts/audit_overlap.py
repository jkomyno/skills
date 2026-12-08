"""Find skills that compete for the same prompts or say the same thing.

Two scores per pair, both cosine similarity over TF-IDF vectors:

- trigger: name, description, tags, and keywords, i.e. everything that decides which prompts reach a skill.
- body: the SKILL.md body, i.e. what the skill says once loaded.

The audit only proposes. Nothing here edits a skill.
"""

from __future__ import annotations

import argparse
import html
import itertools
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import semantic
import skilllib
from terms import tokenize

SHARED_TERM_LIMIT = 8


@dataclass(frozen=True)
class Pair:
    a: str  # skill names, a < b alphabetically
    b: str
    trigger: float  # cosine over name + description + tags + keywords, 0..1
    body: float  # cosine over the body, 0..1
    shared_terms: tuple[str, ...]  # highest combined weight present in both, at most SHARED_TERM_LIMIT
    flagged: bool
    suggestion: str  # "merge" | "differentiate" | "none"
    reason: str  # one plain sentence a maintainer can act on
    semantic_trigger: float | None = None
    semantic_body: float | None = None


# --------------------------------------------------------------------------
# Text model
# --------------------------------------------------------------------------


def tfidf_vectors(docs: dict[str, str]) -> dict[str, dict[str, float]]:
    """Return an L2-normalised TF-IDF vector per document name.

    Sublinear tf (1 + ln tf), smoothed idf (ln((1 + N) / (1 + df)) + 1).
    A document with no usable tokens gets an empty vector.
    """
    counts = {name: Counter(tokenize(text)) for name, text in docs.items()}
    df = Counter(term for c in counts.values() for term in c)
    n = len(docs)
    idf = {term: math.log((1 + n) / (1 + d)) + 1 for term, d in df.items()}
    vectors: dict[str, dict[str, float]] = {}
    for name, c in counts.items():
        weights = {term: (1 + math.log(tf)) * idf[term] for term, tf in c.items()}
        norm = math.sqrt(sum(w * w for w in weights.values()))
        vectors[name] = {term: w / norm for term, w in weights.items()} if norm else {}
    return vectors


def cosine(u: dict[str, float], v: dict[str, float]) -> float:
    """Return the cosine similarity of two sparse vectors; 0.0 when either is empty."""
    if len(u) > len(v):
        u, v = v, u
    dot = sum(w * v[t] for t, w in u.items() if t in v)
    norms = math.sqrt(sum(w * w for w in u.values())) * math.sqrt(sum(w * w for w in v.values()))
    return dot / norms if norms else 0.0


# --------------------------------------------------------------------------
# Pairing and judgement
# --------------------------------------------------------------------------


def _trigger_text(skill: skilllib.Skill) -> str:
    return f"{skill.name} {skill.description} {' '.join(skill.tags)} {' '.join(skill.keywords)}"


def _body_lines(skill: skilllib.Skill) -> int:
    return skill.body.strip().count("\n") + 1


def _routes_to(x: skilllib.Skill, y: skilllib.Skill) -> bool:
    return (x.is_router and y.name in x.routes) or (y.is_router and x.name in y.routes)


def _shared_terms(
    a: str, b: str, trigger_vecs: dict[str, dict[str, float]], body_vecs: dict[str, dict[str, float]]
) -> tuple[str, ...]:
    weight: Counter[str] = Counter()
    for vecs in (trigger_vecs, body_vecs):
        u, v = vecs[a], vecs[b]
        for term in u.keys() & v.keys():
            weight[term] += u[term] * v[term]
    ranked = sorted(weight, key=lambda t: (-weight[t], t))
    return tuple(ranked[:SHARED_TERM_LIMIT])


def _judge(
    x: skilllib.Skill, y: skilllib.Skill, trigger: float, body: float, trigger_threshold: float, body_threshold: float
) -> tuple[bool, str, str]:
    """Return (flagged, suggestion, reason) for one pair; x.name < y.name."""
    if _routes_to(x, y):
        if body >= body_threshold:
            router = x if x.is_router else y
            route = y if router is x else x
            return True, "differentiate", (
                f"Router {router.name} repeats the content of {route.name} instead of only routing; "
                "cut its body down to when to pick each route."
            )
        return False, "none", ""
    if body >= body_threshold:
        short, long_ = sorted((x, y), key=lambda s: (_body_lines(s), s.name))
        return True, "merge", (
            f"The bodies are {body:.0%} similar; fold {short.name} ({_body_lines(short)} lines) "
            f"into {long_.name} ({_body_lines(long_)} lines) and delete {short.name}."
        )
    if trigger >= trigger_threshold:
        return True, "differentiate", (
            f"The descriptions of {x.name} and {y.name} compete for the same prompts while the content differs; "
            "rewrite the descriptions so each names what the other does not cover."
        )
    return False, "none", ""


def _thresholds(config: skilllib.Config, trigger: float | None, body: float | None) -> tuple[float, float]:
    """Return (trigger, body) thresholds, falling back to the [audit] section of skills.toml."""
    return (config.get("audit", "trigger_threshold") if trigger is None else trigger,
            config.get("audit", "body_threshold") if body is None else body)


def _rescore(
    pairs: list[Pair],
    by_name: dict[str, skilllib.Skill],
    trigger_docs: dict[str, str],
    body_docs: dict[str, str],
    embed: semantic.Embed,
    min_score: float,
) -> list[Pair]:
    weak = [pair for pair in pairs if not pair.flagged]
    if not weak:
        return pairs
    # A router and its own route only qualify for semantic body overlap.
    triggers = [p for p in weak if not _routes_to(by_name[p.a], by_name[p.b])]
    bodies = [p for p in weak if body_docs[p.a].strip() and body_docs[p.b].strip()]
    documents = {
        (kind, name): source[name]
        for kind, eligible, source in (("trigger", triggers, trigger_docs), ("body", bodies, body_docs))
        for name in sorted({name for p in eligible for name in (p.a, p.b)})
    }
    if not documents:
        return pairs
    vectors = dict(zip(documents, embed(list(documents.values())), strict=True))

    def similarity(pair: Pair, kind: str) -> float | None:
        first, second = vectors.get((kind, pair.a)), vectors.get((kind, pair.b))
        return semantic.cosine(first, second) if first and second else None

    out = []
    for pair in pairs:
        if pair.flagged:
            out.append(pair)
            continue
        a, b = by_name[pair.a], by_name[pair.b]
        trigger = None if _routes_to(a, b) else similarity(pair, "trigger")
        body = similarity(pair, "body")
        flagged, suggestion, reason = _judge(a, b, trigger or 0.0, body or 0.0, min_score, min_score)
        out.append(replace(pair, flagged=flagged, suggestion=suggestion,
                           reason=f"Embedding evidence. {reason}" if reason else "",
                           semantic_trigger=round(trigger, 4) if trigger is not None else None,
                           semantic_body=round(body, 4) if body is not None else None))
    return out


def _score(
    skills: list[skilllib.Skill],
    config: skilllib.Config,
    trigger_threshold: float | None,
    body_threshold: float | None,
    anchor: str | None,
    embed: semantic.Embed | None = None,
    semantic_min_score: float = semantic.MIN_SCORE,
) -> list[Pair]:
    trigger_threshold, body_threshold = _thresholds(config, trigger_threshold, body_threshold)
    trigger_docs = {s.name: _trigger_text(s) for s in skills}
    body_docs = {s.name: s.body for s in skills}
    trigger_vecs = tfidf_vectors(trigger_docs)
    body_vecs = tfidf_vectors(body_docs)
    pairs: list[Pair] = []
    for x, y in itertools.combinations(sorted(skills, key=lambda s: s.name), 2):
        if anchor is not None and anchor not in (x.name, y.name):
            continue
        trigger = round(cosine(trigger_vecs[x.name], trigger_vecs[y.name]), 4)
        body = round(cosine(body_vecs[x.name], body_vecs[y.name]), 4)
        flagged, suggestion, reason = _judge(x, y, trigger, body, trigger_threshold, body_threshold)
        pairs.append(Pair(x.name, y.name, trigger, body, _shared_terms(x.name, y.name, trigger_vecs, body_vecs),
                          flagged, suggestion, reason))
    if embed is not None:
        pairs = _rescore(pairs, {s.name: s for s in skills}, trigger_docs, body_docs, embed, semantic_min_score)
    return sorted(pairs, key=lambda p: (
        -max(p.trigger, p.body, p.semantic_trigger or 0, p.semantic_body or 0), p.a, p.b,
    ))


def audit(
    skills: list[skilllib.Skill],
    config: skilllib.Config,
    *,
    trigger_threshold: float | None = None,
    body_threshold: float | None = None,
    embed: semantic.Embed | None = None,
    semantic_min_score: float = semantic.MIN_SCORE,
) -> list[Pair]:
    """Return every unordered pair of skills, most similar first, flagged where they overlap.

    Lexical thresholds default to the [audit] section of skills.toml.
    If provided, embed checks additional overlap for otherwise-unflagged pairs.
    """
    return _score(skills, config, trigger_threshold, body_threshold, anchor=None,
                  embed=embed, semantic_min_score=semantic_min_score)


def compare(candidate: skilllib.Skill, skills: list[skilllib.Skill], config: skilllib.Config) -> list[Pair]:
    """Return the pairs between a candidate and each existing skill, most similar first.

    The candidate must not be in skills. Vectors are built over skills plus the candidate.
    """
    return _score([*skills, candidate], config, None, None, anchor=candidate.name)


# --------------------------------------------------------------------------
# HTML report
# --------------------------------------------------------------------------

_CSS = """
:root{color-scheme:light dark;--bg:#fafaf9;--fg:#1c1917;--muted:#57534e;--line:#d6d3d1;--card:#fff;--track:#e7e5e4;
--trigger:#2563eb;--body:#c2410c;--merge:#b91c1c;--differentiate:#a16207;--none:#57534e}
@media (prefers-color-scheme:dark){:root{--bg:#1c1917;--fg:#f5f5f4;--muted:#a8a29e;--line:#44403c;--card:#292524;
--track:#44403c;--trigger:#60a5fa;--body:#fb923c;--merge:#f87171;--differentiate:#facc15;--none:#a8a29e}}
body{margin:0;padding:2rem 1rem;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:72rem;margin:0 auto}
h1{font-size:1.6rem;margin:0 0 .25rem}h2{font-size:1.1rem;margin:2rem 0 .75rem}
p.meta{color:var(--muted);margin:.25rem 0}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line)}
th,td{text-align:left;padding:.5rem .6rem;vertical-align:top;border-bottom:1px solid var(--line)}
th{font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
td.num{white-space:nowrap}
.tier{display:inline-block;margin-left:.4rem;padding:0 .4rem;border:1px solid var(--line);border-radius:.6rem;
font-size:.75rem;color:var(--muted)}
.bar{display:inline-block;width:5rem;height:.5rem;margin-right:.4rem;background:var(--track);border-radius:.25rem;
vertical-align:middle;overflow:hidden}
.bar i{display:block;height:100%}
.bar.trigger i{background:var(--trigger)}.bar.body i{background:var(--body)}
.tag{font-weight:600}.tag.merge{color:var(--merge)}.tag.differentiate{color:var(--differentiate)}.tag.none{color:var(--none)}
code{font:13px ui-monospace,monospace;margin-right:.35rem}
.desc td{padding:0 .6rem .8rem}
.desc div{display:grid;grid-template-columns:1fr 1fr;gap:1rem;color:var(--muted);font-size:.9rem}
details{margin-top:2rem}summary{cursor:pointer;font-weight:600}
details table{margin-top:.75rem;font-size:.9rem}
"""


def _embedding_suffix(score: float | None) -> str:
    return f" (embedding {score:.3f})" if score is not None else ""


def _bar(kind: str, value: float, embedding: float | None) -> str:
    width = max(0.0, min(1.0, value)) * 100
    return (f'<span class="bar {kind}"><i style="width:{width:.1f}%"></i></span>'
            f"{value:.3f}{_embedding_suffix(embedding)}")


def _name_cell(name: str, by_name: dict[str, skilllib.Skill]) -> str:
    skill = by_name.get(name)
    tier = f'<span class="tier">{html.escape(skill.tier)}</span>' if skill else ""
    return f"<strong>{html.escape(name)}</strong>{tier}"


def _description(name: str, by_name: dict[str, skilllib.Skill]) -> str:
    skill = by_name.get(name)
    text = skill.description if skill else ""
    return f"<p><strong>{html.escape(name)}</strong><br>{html.escape(text)}</p>"


def _flagged_rows(pairs: list[Pair], by_name: dict[str, skilllib.Skill]) -> str:
    rows = []
    for p in pairs:
        terms = "".join(f"<code>{html.escape(t)}</code>" for t in p.shared_terms)
        rows.append(
            f"<tr><td>{_name_cell(p.a, by_name)}<br>{_name_cell(p.b, by_name)}</td>"
            f'<td class="num">{_bar("trigger", p.trigger, p.semantic_trigger)}</td>'
            f'<td class="num">{_bar("body", p.body, p.semantic_body)}</td>'
            f"<td>{terms}</td>"
            f'<td><span class="tag {html.escape(p.suggestion)}">{html.escape(p.suggestion)}</span></td>'
            f"<td>{html.escape(p.reason)}</td></tr>\n"
            f'<tr class="desc"><td colspan="6"><div>{_description(p.a, by_name)}{_description(p.b, by_name)}'
            "</div></td></tr>"
        )
    return "\n".join(rows)


def _all_rows(pairs: list[Pair]) -> str:
    return "\n".join(
        f"<tr><td>{html.escape(p.a)} / {html.escape(p.b)}</td>"
        f"<td>{p.trigger:.3f}{_embedding_suffix(p.semantic_trigger)}</td>"
        f"<td>{p.body:.3f}{_embedding_suffix(p.semantic_body)}</td>"
        f'<td><span class="tag {html.escape(p.suggestion)}">{html.escape(p.suggestion)}</span></td></tr>'
        for p in pairs
    )


def render_html(
    pairs: list[Pair],
    skills: list[skilllib.Skill],
    config: skilllib.Config,
    *,
    trigger_threshold: float | None = None,
    body_threshold: float | None = None,
    semantic_min_score: float | None = None,
) -> str:
    """Return the overlap report as one self-contained HTML document (inline CSS, no scripts).

    The thresholds shown default to the [audit] section; pass the values the audit
    ran with when they were overridden.
    """
    trigger_threshold, body_threshold = _thresholds(config, trigger_threshold, body_threshold)
    by_name = {s.name: s for s in skills}
    flagged = [p for p in pairs if p.flagged]
    head = "<th>Pair</th><th>Trigger</th><th>Body</th><th>Shared terms</th><th>Suggestion</th><th>Reason</th>"
    if flagged:
        rows = _flagged_rows(flagged, by_name)
        flagged_block = f"<table><thead><tr>{head}</tr></thead><tbody>\n{rows}\n</tbody></table>"
    else:
        flagged_block = "<p>No pairs are flagged. No two skills overlap above the thresholds.</p>"
    embedding_note = (f'<p class="meta">Embedding cosine threshold {semantic_min_score:.2f} for pairs '
                      'with weak lexical evidence.</p>' if semantic_min_score is not None else "")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Skill overlap audit</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>Skill overlap audit</h1>
<p class="meta">{len(skills)} skills, {len(pairs)} pairs, {len(flagged)} flagged.</p>
<p class="meta">Trigger threshold {trigger_threshold:.2f} (name, description, tags, keywords). \
Body threshold {body_threshold:.2f} (SKILL.md body). The audit only proposes; nothing is merged automatically.</p>
{embedding_note}
<h2>Flagged pairs</h2>
{flagged_block}
<details>
<summary>All {len(pairs)} pairs</summary>
<table><thead><tr><th>Pair</th><th>Trigger</th><th>Body</th><th>Suggestion</th></tr></thead>
<tbody>
{_all_rows(pairs)}
</tbody></table>
</details>
</main>
</body>
</html>
"""


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def format_table(pairs: list[Pair]) -> str:
    """Return an aligned text table of pairs with scores, suggestion, and reason."""
    header = ("pair", "trigger", "body", "suggestion", "reason")
    rows = [(f"{p.a} <> {p.b}", f"{p.trigger:.3f}{_embedding_suffix(p.semantic_trigger)}",
             f"{p.body:.3f}{_embedding_suffix(p.semantic_body)}", p.suggestion, p.reason) for p in pairs]
    widths = [max(len(r[i]) for r in (header, *rows)) for i in range(4)]
    lines = [
        "  ".join([*(cell.ljust(widths[i]) for i, cell in enumerate(r[:4])), r[4]]).rstrip()
        for r in (header, *rows)
    ]
    return "\n".join(lines)


def _summary(pairs: list[Pair], skill_count: int, report: Path | None) -> str:
    flagged = [p for p in pairs if p.flagged]
    merges = sum(p.suggestion == "merge" for p in flagged)
    differs = sum(p.suggestion == "differentiate" for p in flagged)
    where = f"report: {report}" if report else "report: skipped"
    return (f"{skill_count} skills, {len(pairs)} pairs, {len(flagged)} flagged "
            f"({merges} merge, {differs} differentiate); {where}")


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_corpus(args.root)
    config = corpus.config
    trigger_threshold, body_threshold = _thresholds(config, args.trigger_threshold, args.body_threshold)
    try:
        pairs = audit(corpus.skills, config, trigger_threshold=trigger_threshold, body_threshold=body_threshold,
                      embed=semantic.embed if args.semantic else None, semantic_min_score=args.semantic_min_score)
    except semantic.EmbeddingsError as exc:
        raise SystemExit(str(exc)) from None
    flagged = [p for p in pairs if p.flagged]

    report: Path | None = None
    if not args.no_html:
        report = args.html or corpus.root / "data" / "overlap.html"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(render_html(pairs, corpus.skills, config, trigger_threshold=trigger_threshold,
                                      body_threshold=body_threshold,
                                      semantic_min_score=args.semantic_min_score if args.semantic else None),
                          encoding="utf-8")

    if args.json:
        print(json.dumps([{key: value for key, value in asdict(pair).items() if value is not None}
                          for pair in pairs], indent=2))
    else:
        shown = pairs if args.all else flagged
        print(format_table(shown) if shown else "no overlapping pairs")
        print(_summary(pairs, len(corpus.skills), report))
    return 1 if args.fail_on_flagged and flagged else 0


def register(sub: argparse._SubParsersAction) -> None:
    helptext = "find skills that compete for the same prompts or repeat each other (proposes only)"
    parser = sub.add_parser("audit", help=helptext, description=helptext)
    parser.add_argument("--html", type=Path, help="report path (default: <root>/data/overlap.html)")
    parser.add_argument("--no-html", action="store_true", help="do not write the HTML report")
    parser.add_argument("--json", action="store_true", help="print every pair as JSON and nothing else")
    parser.add_argument("--all", action="store_true", help="list every pair, not only flagged ones")
    parser.add_argument("--trigger-threshold", type=float, help="override [audit] trigger_threshold")
    parser.add_argument("--body-threshold", type=float, help="override [audit] body_threshold")
    parser.add_argument("--fail-on-flagged", action="store_true", help="exit 1 when any pair is flagged")
    semantic.add_arguments(parser)
    parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="audit"))
