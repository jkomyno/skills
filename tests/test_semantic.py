"""Opt-in embeddings through both CLI commands."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

import skills_cli


@pytest.fixture
def embedding_server(monkeypatch):
    requests = []

    def vector(text: str) -> list[float]:
        if text.startswith(("scrutinize edits", "review-diff ", "Switch reads", "Transfer requests")):
            return [2, 0, 0]
        if text.startswith("move-queries "):
            return [0, 1, 0]
        return [0, 0, 1]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            if body["model"] == "unavailable":
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b"sensitive provider detail")
                return
            rows = [{"index": i, "embedding": vector(s)} for i, s in enumerate(body["input"])]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"data": rows[::-1]}).encode())

        def log_message(self, _format, *_args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        monkeypatch.setenv("SKILLS_EMBEDDINGS_URL", f"http://127.0.0.1:{server.server_port}/v1/embeddings")
        monkeypatch.setenv("SKILLS_EMBEDDINGS_MODEL", "fixture")
        monkeypatch.delenv("SKILLS_EMBEDDINGS_API_KEY", raising=False)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        try:
            yield requests
        finally:
            server.shutdown()
            thread.join()


def run(builder, *args):
    return skills_cli.main(["--root", str(builder.root), *args])


def test_route_semantics_respects_scope_and_matches_without_shared_terms(small_corpus, embedding_server, capsys):
    args = ("route", "scrutinize edits", "--tier", "atomic", "--surface-only", "--json")
    assert run(small_corpus, *args) == 1
    assert json.loads(capsys.readouterr().out) == []
    assert not embedding_server

    assert run(small_corpus, *args, "--semantic") == 0
    hit, = json.loads(capsys.readouterr().out)
    assert (hit["name"], hit["coverage"], hit["semantic_score"], hit["routers"]) == ("review-diff", 0, 1, ["review"])
    (path, request), = embedding_server
    assert path == "/v1/embeddings" and request["model"] == "fixture"
    assert request["input"][0] == "scrutinize edits"
    assert len(request["input"]) == 5  # prompt plus four atomic skills
    assert all("hunk" not in text for text in request["input"])


def test_strong_lexical_route_never_calls_embedding_provider(small_corpus, embedding_server, capsys):
    args = ("route", "review diff", "--tier", "atomic", "--json")
    assert run(small_corpus, *args) == 0
    lexical = capsys.readouterr().out
    assert run(small_corpus, *args, "--semantic") == 0
    assert capsys.readouterr().out == lexical
    assert not embedding_server


def test_semantic_route_promotes_paraphrase_over_weak_hit(small_corpus, embedding_server, capsys):
    args = ("route", "scrutinize edits keeping commit etiquette", "--tier", "atomic", "--json")
    assert run(small_corpus, *args) == 0
    assert json.loads(capsys.readouterr().out)[0]["name"] == "commit-message"

    assert run(small_corpus, *args, "--semantic") == 0
    hits = json.loads(capsys.readouterr().out)
    assert [hit["name"] for hit in hits[:2]] == ["review-diff", "commit-message"]
    assert "semantic_score" not in hits[1]


def test_embedding_error_reports_status_without_provider_response(small_corpus, embedding_server, monkeypatch):
    monkeypatch.setenv("SKILLS_EMBEDDINGS_MODEL", "unavailable")
    with pytest.raises(SystemExit, match="^embeddings endpoint returned HTTP 401$"):
        run(small_corpus, "route", "scrutinize edits", "--semantic")


def test_audit_flags_semantic_body_overlap_separately(builder, embedding_server, capsys):
    builder.skill("atomic", "rotate-cache", description="Replace replicas.", body="Switch reads from the live node.")
    builder.skill("atomic", "move-queries", description="Recover a server.", body="Transfer requests to the standby.")
    args = ("audit", "--json", "--no-html", "--fail-on-flagged")
    assert run(builder, *args) == 0
    lexical, = json.loads(capsys.readouterr().out)
    assert not lexical["flagged"]
    assert not embedding_server

    assert run(builder, *args, "--semantic") == 1
    pair, = json.loads(capsys.readouterr().out)
    assert pair["flagged"] and pair["suggestion"] == "merge"
    assert pair["body"] == lexical["body"] and pair["trigger"] == lexical["trigger"]
    assert pair["semantic_body"] == 1 and pair["semantic_trigger"] == 0
    assert "Embedding" in pair["reason"]


def test_audit_ignores_trigger_overlap_between_a_router_and_its_route(builder, embedding_server, capsys):
    builder.skill("routers", "review", metadata={"routes": "check-patch"}, body="Switch reads from the live node.")
    builder.skill("atomic", "check-patch", body="Find the compiler error and rerun the tests.")
    assert run(builder, "audit", "--json", "--no-html", "--semantic", "--fail-on-flagged") == 0
    pair, = json.loads(capsys.readouterr().out)
    assert not pair["flagged"]
    assert pair["semantic_body"] == 0
    assert "semantic_trigger" not in pair
    (_, request), = embedding_server
    assert len(request["input"]) == 2  # bodies alone


def test_audit_skips_embedding_on_pairs_already_flagged(builder, embedding_server, capsys):
    for name in ("first-skill", "second-skill"):
        builder.skill("atomic", name, body="Find the compiler error and rerun the tests.")
    args = ("audit", "--json", "--no-html")
    assert run(builder, *args) == 0
    lexical = capsys.readouterr().out
    assert run(builder, *args, "--semantic") == 0
    assert capsys.readouterr().out == lexical
    assert not embedding_server
