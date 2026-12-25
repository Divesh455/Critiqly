from unittest.mock import MagicMock, patch

from app.core.config import get_settings
from app.rag.embeddings import GeminiEmbedder, OllamaEmbedder, get_embedder


def test_gemini_embedder_uses_768_dim_and_task_types():
    client = MagicMock()
    client.embed_documents.return_value = [[0.1] * 768]
    client.embed_query.return_value = [0.2] * 768

    with patch("app.rag.embeddings.GoogleGenerativeAIEmbeddings", return_value=client):
        emb = GeminiEmbedder(api_key="test-key", model="gemini-embedding-001")
        docs = emb.embed_documents(["def hello(): pass"])
        query = emb.embed_query("hello function")

    assert len(docs[0]) == 768
    assert len(query) == 768
    client.embed_documents.assert_called_once_with(
        ["def hello(): pass"],
        task_type="RETRIEVAL_DOCUMENT",
        output_dimensionality=768,
    )
    client.embed_query.assert_called_once_with(
        "hello function",
        task_type="RETRIEVAL_QUERY",
        output_dimensionality=768,
    )


def test_get_embedder_switches_by_provider(monkeypatch):
    settings = get_settings()
    get_embedder.cache_clear()
    try:
        monkeypatch.setattr(settings, "embedding_provider", "ollama")
        assert isinstance(get_embedder(), OllamaEmbedder)

        get_embedder.cache_clear()
        monkeypatch.setattr(settings, "embedding_provider", "gemini")
        monkeypatch.setattr(settings, "gemini_api_key", "test-key")
        with patch("app.rag.embeddings.GoogleGenerativeAIEmbeddings", return_value=MagicMock()):
            assert isinstance(get_embedder(), GeminiEmbedder)
    finally:
        get_embedder.cache_clear()
