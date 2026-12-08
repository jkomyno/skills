"""Opt-in embeddings from an OpenAI-compatible HTTP endpoint."""

from __future__ import annotations

import argparse
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from http.client import HTTPException

Vector = tuple[float, ...]
Embed = Callable[[list[str]], list[Vector]]

MIN_SCORE = 0.8
BATCH_SIZE = 32
MAX_TEXT = 6000
MAX_RESPONSE = 8 * 1024 * 1024


class EmbeddingsError(ValueError):
    """The configured endpoint could not supply valid embeddings."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cosine(a: Vector, b: Vector) -> float:
    """Dense cosine similarity in [-1, 1]."""
    scale = math.hypot(*a) * math.hypot(*b)
    if not scale:
        return 0.0
    dot = math.fsum(x * y for x, y in zip(a, b, strict=True))
    return max(-1.0, min(1.0, dot / scale))


def _endpoint() -> tuple[str, str, str]:
    url = os.environ.get("SKILLS_EMBEDDINGS_URL", "").strip()
    model = os.environ.get("SKILLS_EMBEDDINGS_MODEL", "").strip()
    if not url or not model:
        raise EmbeddingsError("set SKILLS_EMBEDDINGS_URL and SKILLS_EMBEDDINGS_MODEL to use --semantic")
    try:
        parsed = urllib.parse.urlsplit(url)
        is_local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        valid_scheme = parsed.scheme == "https" or (parsed.scheme == "http" and is_local)
        if not valid_scheme or not parsed.hostname or parsed.username is not None or parsed.fragment:
            raise ValueError
    except ValueError:
        raise EmbeddingsError("use an HTTPS embeddings endpoint or a loopback HTTP URL") from None
    return url, model, os.environ.get("SKILLS_EMBEDDINGS_API_KEY", "")


def _vectors(payload: bytes, count: int) -> list[Vector]:
    try:
        rows = json.loads(payload)["data"]
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError
        by_index: dict[int, Vector] = {}
        for row in rows:
            index = row["index"]
            values = row["embedding"]
            if type(index) is not int or not 0 <= index < count or index in by_index:
                raise ValueError
            if not isinstance(values, list) or not values or not all(type(v) in (int, float) for v in values):
                raise ValueError
            vector = tuple(float(v) for v in values)
            norm = math.hypot(*vector)
            if not math.isfinite(norm) or not norm:
                raise ValueError
            by_index[index] = tuple(value / norm for value in vector)
        return [by_index[i] for i in range(count)]
    except (ValueError, KeyError, TypeError, OverflowError):
        raise EmbeddingsError("embeddings endpoint returned invalid vectors") from None


def embed(texts: list[str]) -> list[Vector]:
    """Embed inputs in request order with bounded request and response sizes."""
    if not texts:
        return []
    url, model, key = _endpoint()
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    opener = urllib.request.build_opener(_NoRedirect())
    vectors = []
    for offset in range(0, len(texts), BATCH_SIZE):
        batch = [text[:MAX_TEXT] for text in texts[offset : offset + BATCH_SIZE]]
        payload = json.dumps({"model": model, "input": batch, "encoding_format": "float"}).encode()
        try:
            request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with opener.open(request, timeout=15) as response:
                encoded = response.read(MAX_RESPONSE + 1)
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            raise EmbeddingsError(f"embeddings endpoint returned HTTP {code}") from None
        except (OSError, ValueError, HTTPException):
            raise EmbeddingsError("could not reach embeddings endpoint") from None
        if len(encoded) > MAX_RESPONSE:
            raise EmbeddingsError("embeddings response exceeded the size limit")
        vectors.extend(_vectors(encoded, len(batch)))
    if any(len(vector) != len(vectors[0]) for vector in vectors):
        raise EmbeddingsError("embeddings endpoint returned inconsistent vector dimensions")
    return vectors


def _threshold(raw: str) -> float:
    value = float(raw)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError("embedding similarity must be greater than 0 and at most 1")
    return value


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--semantic", action="store_true", help="use embeddings when lexical evidence is weak")
    parser.add_argument("--semantic-min-score", type=_threshold, default=MIN_SCORE,
                        help=f"minimum cosine for embedding matches (default {MIN_SCORE})")
