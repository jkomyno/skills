"""Build the SQLite FTS5 index over the skills corpus.

Niche skills are written to their own FTS table (niche_fts). The general
table (general_fts) never contains them, so no query against the general
index can return a niche skill by forgetting a filter.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

import skilllib
from skilllib import Corpus

INDEX_VERSION = "3"
BASE = "base"
BASE_COLUMNS = ("name", "description", "tags", "keywords", "body")

_TABLES = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE skills (
    name TEXT PRIMARY KEY,
    tier TEXT NOT NULL,
    path TEXT NOT NULL,
    description TEXT NOT NULL,
    tags TEXT NOT NULL,
    keywords TEXT NOT NULL,
    routes TEXT NOT NULL,
    requires_cli TEXT NOT NULL,
    origin TEXT NOT NULL,
    is_router INTEGER NOT NULL,
    is_niche INTEGER NOT NULL,
    harness_notes TEXT NOT NULL,
    body TEXT NOT NULL
);
-- The full text one harness loads. 'base' is SKILL.md as written; a harness
-- id is the body with that harness's addenda composed in.
CREATE TABLE views (
    name TEXT NOT NULL,
    harness TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (name, harness)
);
"""


def notes_column(harness: str) -> str:
    """FTS column holding one harness's addenda text."""
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", harness):
        raise ValueError(f"harness id {harness!r} must be lowercase letters, digits and hyphens")
    return f"notes_{harness.replace('-', '_')}"


def fts_columns(corpus: Corpus) -> list[str]:
    """Searchable columns: the base five, then one notes column per harness.

    Each skill is exactly one FTS row. Addenda live in their own columns so a
    query can include one harness's notes without duplicating rows, which
    would skew BM25 document frequencies.
    """
    return [*BASE_COLUMNS, *(notes_column(h) for h in sorted(corpus.config.harnesses))]


def schema(corpus: Corpus) -> str:
    columns = ", ".join(fts_columns(corpus))
    fts = f"USING fts5({columns}, tier UNINDEXED, tokenize = 'porter unicode61')"
    return f"{_TABLES}CREATE VIRTUAL TABLE general_fts {fts};\nCREATE VIRTUAL TABLE niche_fts {fts};\n"


def index_fingerprint(corpus: Corpus) -> str:
    return f"{INDEX_VERSION}:{skilllib.fingerprint(corpus.root, corpus.overlays)}"


def build(conn: sqlite3.Connection, corpus: Corpus) -> dict:
    """Create the schema and index every loadable skill. Returns row counts."""
    conn.executescript(schema(corpus))
    harnesses = sorted(corpus.config.harnesses)
    columns = [*fts_columns(corpus), "tier"]
    placeholders = ", ".join("?" for _ in columns)
    counts = {"skills": 0, "routers": 0, "atomic": 0, "niche": 0, "views": 0}
    seen: set[str] = set()
    for skill in sorted(corpus.skills, key=lambda s: s.name):
        if skill.name in seen:  # duplicate names are a lint error; index the first
            continue
        seen.add(skill.name)
        tags = ", ".join(skill.tags)
        keywords = ", ".join(skill.keywords)
        conn.execute(
            "INSERT INTO skills VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (skill.name, skill.tier, skill.rel, skill.description, tags, keywords, ", ".join(skill.routes),
             ", ".join(skill.requires_cli), skill.origin, int(skill.is_router), int(skill.is_niche),
             skill.harness_notes, skill.body),
        )
        notes = []
        conn.execute("INSERT INTO views VALUES (?, ?, ?)",
                     (skill.name, BASE, skilllib.compose_body(corpus, skill, None)))
        counts["views"] += 1
        for harness in harnesses:
            addenda = skilllib.addenda_for(corpus, skill, harness)
            notes.append("\n\n".join(a.text for a in addenda))
            if addenda:
                conn.execute("INSERT INTO views VALUES (?, ?, ?)",
                             (skill.name, harness, skilllib.compose_body(corpus, skill, harness)))
                counts["views"] += 1
        table = "niche_fts" if skill.is_niche else "general_fts"
        conn.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
            (skill.name, skill.description, tags, keywords, skill.body.strip(), *notes, skill.tier),
        )
        counts["skills"] += 1
        counts[skill.tier] += 1
    conn.execute("INSERT INTO meta VALUES ('fingerprint', ?)", (index_fingerprint(corpus),))
    conn.execute("INSERT INTO meta VALUES ('harnesses', ?)", (",".join(harnesses),))
    conn.commit()
    return counts


def indexed_harnesses(conn: sqlite3.Connection) -> list[str]:
    row = conn.execute("SELECT value FROM meta WHERE key = 'harnesses'").fetchone()
    return [h for h in (row[0].split(",") if row else []) if h]


def build_memory(corpus: Corpus) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    build(conn, corpus)
    return conn


def write_index(corpus: Corpus, db_path: Path) -> dict:
    """Rebuild the database file atomically. Returns row counts."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(dir=db_path.parent, suffix=".tmp")
    os.close(handle)
    try:
        conn = sqlite3.connect(tmp)
        counts = build(conn, corpus)
        conn.close()
        os.replace(tmp, db_path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return counts


def default_db_path(corpus: Corpus) -> Path:
    return corpus.root / "data" / "skills.db"


def open_index(corpus: Corpus, db_path: Path | None = None) -> sqlite3.Connection:
    """Return a connection to an index that matches the corpus on disk.

    The database file is a cache keyed by a fingerprint of the corpus. A
    missing, stale, or unreadable file is rebuilt; if the file cannot be
    written, the index is built in memory instead.
    """
    path = db_path or default_db_path(corpus)
    wanted = index_fingerprint(corpus)
    if path.is_file():
        conn = sqlite3.connect(path)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'fingerprint'").fetchone()
            if row and row[0] == wanted:
                return conn
        except sqlite3.DatabaseError:
            pass
        conn.close()
    try:
        write_index(corpus, path)
        return sqlite3.connect(path)
    except OSError:
        return build_memory(corpus)


def run(args: argparse.Namespace) -> int:
    corpus = skilllib.load_from_args(args)
    problems = skilllib.validate(corpus)
    failed = skilllib.errors(problems) or (args.strict and problems)
    if problems:
        print(skilllib.format_problems(problems), file=sys.stderr)

    if args.check:
        counts = build(sqlite3.connect(":memory:"), corpus)
    elif failed:
        print("index not written: fix the errors above", file=sys.stderr)
        return 1
    else:
        counts = write_index(corpus, args.db or default_db_path(corpus))

    summary = {**counts, "errors": len(skilllib.errors(problems)),
               "warnings": len(problems) - len(skilllib.errors(problems))}
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        verb = "checked" if args.check else "indexed"
        print(f"{verb} {counts['skills']} skills "
              f"({counts['routers']} routers, {counts['atomic']} atomic, {counts['niche']} niche), "
              f"{summary['errors']} errors, {summary['warnings']} warnings")
    return 1 if failed else 0


def register(sub: argparse._SubParsersAction) -> None:
    for name, helptext in (
        ("index", "validate the corpus and rebuild data/skills.db"),
        ("lint", "validate the corpus without writing anything (same as: index --check)"),
    ):
        parser = sub.add_parser(name, help=helptext, description=helptext)
        parser.add_argument("--check", action="store_true", default=(name == "lint"),
                            help="validate and build in memory; write nothing")
        parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
        parser.add_argument("--db", type=Path, help="database path (default: data/skills.db)")
        parser.add_argument("--json", action="store_true", help="print the summary as JSON")
        parser.set_defaults(func=run)


if __name__ == "__main__":
    raise SystemExit(skilllib.run_standalone(register, default="index"))
