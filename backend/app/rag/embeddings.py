from functools import lru_cache
from typing import Protocol

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_ollama import OllamaEmbeddings

from app.core.config import get_settings
from app.core.errors import ModelError


class Embedder(Protocol):
    name: str

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class OllamaEmbedder:
    def __init__(self) -> None:
        settings = get_settings()
        self.name = settings.ollama_embedding_model
        self._client = OllamaEmbeddings(model=self.name, base_url=settings.ollama_base_url)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        try:
            # nomic-embed-text expects a task prefix
            return self._client.embed_documents([f"search_document: {t}" for t in texts])
        except Exception as exc:
            raise ModelError("Embedding failed. Is Ollama running with the model pulled?") from exc

    def embed_query(self, text: str) -> list[float]:
        try:
            return self._client.embed_query(f"search_query: {text}")
        except Exception as exc:
            raise ModelError("Embedding failed. Is Ollama running with the model pulled?") from exc


class GeminiEmbedder:
    """Cloud-friendly embeddings via Google Gemini API pinned to EMBEDDING_DIMENSION (768)."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self._api_key = api_key or settings.gemini_api_key or ""
        self.name = model or settings.gemini_embedding_model
        self._dim = settings.embedding_dimension
        if not self._api_key:
            raise ModelError("GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini")
        self._client = GoogleGenerativeAIEmbeddings(
            model=self.name,
            google_api_key=self._api_key,
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        try:
            return self._client.embed_documents(
                texts,
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=self._dim,
            )
        except Exception as exc:
            raise ModelError(
                f"Gemini embedding failed. Check GEMINI_API_KEY and {self.name}."
            ) from exc

    def embed_query(self, text: str) -> list[float]:
        try:
            return self._client.embed_query(
                text,
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=self._dim,
            )
        except Exception as exc:
            raise ModelError(
                f"Gemini embedding failed. Check GEMINI_API_KEY and {self.name}."
            ) from exc


@lru_cache
def get_embedder() -> Embedder:
    if get_settings().using_gemini_embeddings:
        return GeminiEmbedder()
    return OllamaEmbedder()
