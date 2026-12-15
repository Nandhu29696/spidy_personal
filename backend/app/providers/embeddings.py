"""Embeddings for consented memory (blueprint §5.4, §7.3, §7.6; ADR 0036).

`SPIDY_EMBEDDINGS_PROVIDER` picks one:

- `off` (the default): no embeddings. Memory recall ranks by keywords only.
- `azure`: Azure OpenAI `text-embedding-3-small`, the blueprint's choice,
  because it can run in UAE North (Standard Regional). It needs
  `SPIDY_AZURE_OPENAI_ENDPOINT`, `SPIDY_AZURE_OPENAI_API_KEY` and the
  deployment name. **Not yet run against Azure**: no Azure resource exists
  for this project, so it is tested against a stand-in HTTP transport only.
  Missing settings turn it off, with a warning, rather than failing a turn.
- `gemini` (ADR 0046): Google's `gemini-embedding-001` with `GEMINI_API_KEY`,
  768 numbers per text, normalised. Tested against a stand-in HTTP transport;
  it runs only when the user turns it on. Without a key it is off, with a
  warning.
- `mock`: a **MOCK** for tests and local checks. It hashes words into 256
  numbers. It is not a language model and does not understand meaning:
  "car" and "vehicle" share nothing. It never leaves the server.

Vectors from different models cannot be compared, so every stored vector
records its model and recall compares only vectors of the current model.
"""

import hashlib
import logging
import math
import re
import unicodedata
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger("spidy.embeddings")


class EmbeddingProvider(Protocol):
    model: str
    dims: int
    # False for a provider that runs on this server and is never billed.
    metered: bool

    async def embed(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        """One vector per text, in order, and usage: {"model", "prompt_tokens"}."""
        ...


class EmbeddingError(RuntimeError):
    pass


# ----------------------------------------------------------------- the mock
_WORD = re.compile(r"\w+", re.UNICODE)


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm else vector


class MockEmbeddings:
    """MOCK: feature hashing of words, so tests and local checks can run the
    vector path without a model. Shared words make vectors close; meaning
    does not."""

    model = "mock-hash-256"
    dims = 256
    metered = False

    async def embed(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        vectors = []
        for text in texts:
            vector = [0.0] * self.dims
            for word in _WORD.findall(unicodedata.normalize("NFKC", text).casefold()):
                digest = hashlib.sha256(word.encode("utf-8")).digest()
                vector[int.from_bytes(digest[:4], "big") % self.dims] += 1.0 if digest[4] & 1 else -1.0
            vectors.append(_unit(vector))
        return vectors, {"model": self.model, "prompt_tokens": 0}


# ------------------------------------------------------------- Azure OpenAI
class AzureOpenAIEmbeddings:
    """Azure OpenAI embeddings REST call (`POST .../openai/deployments/{d}/embeddings`).
    Not yet run against Azure (see the module note)."""

    metered = True

    def __init__(self, *, endpoint: str, api_key: str, deployment: str, api_version: str, model: str,
                 dims: int, timeout_seconds: float, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url = f"{endpoint.rstrip('/')}/openai/deployments/{deployment}/embeddings"
        self._api_key = api_key
        self._api_version = api_version
        self._timeout = timeout_seconds
        self._transport = transport
        self.model = model
        self.dims = dims

    async def embed(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(self._url, params={"api-version": self._api_version},
                                         headers={"api-key": self._api_key}, json={"input": texts})
        if response.status_code != 200:
            raise EmbeddingError(f"embeddings call failed with HTTP {response.status_code}")
        body = response.json()
        rows = sorted(body.get("data") or [], key=lambda row: row.get("index", 0))
        if len(rows) != len(texts):
            raise EmbeddingError("embeddings call returned the wrong number of vectors")
        vectors = [[float(v) for v in row["embedding"]] for row in rows]
        usage = body.get("usage") or {}
        return vectors, {"model": self.model, "prompt_tokens": int(usage.get("prompt_tokens") or 0)}


# ------------------------------------------------------------------ Gemini
class GeminiEmbeddings:
    """Gemini embeddings REST call (`POST .../models/{model}:batchEmbedContents`).
    The response has no token counts, so usage is estimated at four
    characters a token and marked as an estimate."""

    metered = True

    def __init__(self, *, api_key: str, model: str, dims: int, timeout_seconds: float,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents"
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._transport = transport
        self.model = model
        self.dims = dims

    async def embed(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        body = {"requests": [{"model": f"models/{self.model}", "content": {"parts": [{"text": t}]},
                              "outputDimensionality": self.dims} for t in texts]}
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(self._url, headers={"x-goog-api-key": self._api_key}, json=body)
        if response.status_code != 200:
            raise EmbeddingError(f"embeddings call failed with HTTP {response.status_code}")
        rows = response.json().get("embeddings") or []
        if len(rows) != len(texts):
            raise EmbeddingError("embeddings call returned the wrong number of vectors")
        # Below the full 3,072 numbers Gemini's vectors are not unit length; cosine
        # does not care, but pgvector's inner product would, so they are normalised.
        vectors = [_unit([float(v) for v in row.get("values") or []]) for row in rows]
        if any(len(v) != self.dims for v in vectors):
            raise EmbeddingError("embeddings call returned vectors of the wrong size")
        estimate = sum(math.ceil(len(t) / 4) for t in texts)
        return vectors, {"model": self.model, "prompt_tokens": estimate, "estimated": True}


# ------------------------------------------------------------------ choice
_override: EmbeddingProvider | None = None
_overridden = False


def set_embedding_provider(provider: EmbeddingProvider | None) -> None:
    """Tests and local launchers pick the provider directly."""
    global _override, _overridden
    _override, _overridden = provider, True


def reset_embedding_provider() -> None:
    global _override, _overridden
    _override, _overridden = None, False


def get_embedding_provider() -> EmbeddingProvider | None:
    if _overridden:
        return _override
    settings = get_settings()
    choice = settings.embeddings_provider
    if choice == "mock":
        return MockEmbeddings()
    if choice == "azure":
        if not (settings.azure_openai_endpoint and settings.azure_openai_api_key):
            logger.warning("SPIDY_EMBEDDINGS_PROVIDER=azure without an endpoint and key: embeddings are off")
            return None
        return AzureOpenAIEmbeddings(
            endpoint=settings.azure_openai_endpoint, api_key=settings.azure_openai_api_key,
            deployment=settings.azure_embeddings_deployment, api_version=settings.azure_openai_api_version,
            model="text-embedding-3-small", dims=1536, timeout_seconds=settings.embeddings_timeout_seconds,
        )
    if choice == "gemini":
        if not settings.gemini_api_key:
            logger.warning("SPIDY_EMBEDDINGS_PROVIDER=gemini without GEMINI_API_KEY: embeddings are off")
            return None
        return GeminiEmbeddings(api_key=settings.gemini_api_key, model=settings.gemini_embeddings_model,
                                dims=settings.gemini_embeddings_dims,
                                timeout_seconds=settings.embeddings_timeout_seconds)
    return None
