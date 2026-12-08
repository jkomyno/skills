#!/usr/bin/env python3
"""Terms that job descriptions repeat, ranked by how many JDs use them, and where a CV already carries them.

  jd_terms.py jd-a.md jd-b.txt --resume cv.tex
  pdftotext -layout cv.pdf - | jd_terms.py jd-*.md --resume -
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#]*(?:[./-][A-Za-z0-9+#]+)*")
SENTENCE_BREAK = re.compile(r"[\n;:!?()\[\]]|[.,](?=\s)")
URL = re.compile(r"https?://\S+|\b[\w.-]+@[\w.-]+\.\w+")
LATEX_COMMENT = re.compile(r"(?<!\\)%.*")
LATEX_COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?")

STOPWORDS = frozenset("""
a about above across after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each either else etc even ever every
few for from further had has have having he her here hers him his how i if in into is it its itself just
least less like make makes making many may me might more most much must my need needs no nor not now of
off on once one only or other our ours out over own per plus rather really same say she should so some
such than that the their theirs them then there these they this those through thus to too toward under
until up upon us use used uses using very via want was we well were what when where whether which while
who whom whose why will with within without would yet you your yours
ability able across advantage apply background based benefit benefits best bonus candidate candidates
career company competitive culture day days deep degree demonstrated desire environment equal equity
especially excellent experience experienced expertise familiar familiarity field get good great grow
growing growth help high highly ideal ideally including insurance join looking love new nice opportunity
paid part people plus position preferred proven qualifications related relevant remote requirements
responsibilities role salary seeking skills solid strong success team teams things time track understanding
work working world year years you'll we're you're it's
""".split())


def clean(text: str, latex: bool) -> str:
    if latex:
        text = LATEX_COMMENT.sub("", text)
        text = LATEX_COMMAND.sub(" ", text).replace("{", " ").replace("}", " ")
    return URL.sub(" ", text)


def read(path: str) -> str:
    raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8", errors="replace")
    return clean(raw, path.endswith(".tex"))


def terms(text: str) -> tuple[Counter, dict[str, Counter]]:
    """Counts of unigram and bigram keys, plus the surface forms seen for each key."""
    counts: Counter = Counter()
    forms: dict[str, Counter] = defaultdict(Counter)
    for chunk in SENTENCE_BREAK.split(text):
        words = [w for w in TOKEN.findall(chunk)]
        keep = [w if w.lower() not in STOPWORDS and len(w) > 1 else None for w in words]
        for i, word in enumerate(keep):
            if word is None:
                continue
            counts[word.lower()] += 1
            forms[word.lower()][word] += 1
            nxt = keep[i + 1] if i + 1 < len(keep) else None
            if nxt is not None:
                key = f"{word.lower()} {nxt.lower()}"
                counts[key] += 1
                forms[key][f"{word} {nxt}"] += 1
    return counts, forms


def coverage(term: str, resume: str) -> tuple[int, int | None]:
    pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(term).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])", re.I)
    hits = list(pattern.finditer(resume))
    first = len(resume[: hits[0].start()].split()) if hits else None
    return len(hits), first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("jds", nargs="+", help="job description files (text, Markdown, HTML-free)")
    parser.add_argument("--resume", help="CV text, LaTeX, or - for stdin")
    parser.add_argument("--top", type=int, default=40, help="rows to print (default 40)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    per_jd = [terms(read(path)) for path in args.jds]
    df: Counter = Counter()
    tf: Counter = Counter()
    forms: dict[str, Counter] = defaultdict(Counter)
    for counts, seen in per_jd:
        df.update(counts.keys())
        tf.update(counts)
        for key, surface in seen.items():
            forms[key].update(surface)

    multi_jd = len(args.jds) > 1
    ranked = [k for k in tf if " " not in k or tf[k] >= 2 or (multi_jd and df[k] >= 2)]
    ranked.sort(key=lambda k: (-df[k], -tf[k], k))
    resume = read(args.resume) if args.resume else None
    if resume is not None and not resume.strip():
        parser.error("the CV text is empty; check the extraction command")

    rows = []
    for key in ranked[: args.top]:
        row = {"term": forms[key].most_common(1)[0][0], "jds": df[key], "count": tf[key]}
        if resume is not None:
            row["resume_hits"], row["first_word"] = coverage(key, resume)
        rows.append(row)

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    header = ["term", f"JDs (of {len(args.jds)})", "count"] + (["CV hits", "first word"] if resume is not None else [])
    print("| " + " | ".join(header) + " |")
    print("|" + " --- |" * len(header))
    for row in rows:
        cells = [row["term"], row["jds"], row["count"]]
        if resume is not None:
            cells += [row["resume_hits"], "" if row["first_word"] is None else row["first_word"]]
        print("| " + " | ".join(str(c) for c in cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
