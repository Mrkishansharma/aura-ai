"""
Semantic Memory — Vector-Based Fact & Document Storage (ChromaDB)

Uses ChromaDB (a local vector database) to store and retrieve information
by semantic similarity rather than exact keyword match.

Two separate collections:
  user_memories — facts extracted from conversations (e.g. "user works at Google")
                  Used for personalization — retrieved when query matches semantically.
  documents     — chunks from uploaded files (PDF, DOCX, TXT), used for RAG.
                  When user asks a question, relevant document chunks are retrieved
                  and injected as context into the LLM prompt.

All text is converted to vectors using the Ollama embedding model (nomic-embed-text).
Retrieval uses cosine similarity to find the most relevant stored items.
"""

import uuid
import chromadb
from server.config import CHROMA_DIR, MEMORY_TOP_K, get_logger
from server.memory.embeddings import embed

logger = get_logger(__name__)

CHROMA_DIR.mkdir(parents=True, exist_ok=True)
_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
_collection = _client.get_or_create_collection(
    name="user_memories",
    metadata={"hnsw:space": "cosine"},
)
logger.info("ChromaDB initialized: user_memories collection has %d entries", _collection.count())


async def store_fact(fact: str, metadata: dict | None = None) -> None:
    """Embed a fact string and store it in ChromaDB."""
    logger.debug("Storing fact (%d chars): '%s'", len(fact), fact[:80])
    vector = await embed(fact)
    _collection.add(
        ids=[str(uuid.uuid4())],
        embeddings=[vector],
        documents=[fact],
        metadatas=[metadata or {}],
    )
    logger.debug("Fact stored. Collection size now: %d", _collection.count())


async def retrieve_relevant(query: str, top_k: int = MEMORY_TOP_K) -> list[str]:
    """Return the most semantically similar stored facts for a query."""
    if _collection.count() == 0:
        logger.debug("Memory collection is empty — no memories to retrieve")
        return []
    vector = await embed(query)
    k = min(top_k, _collection.count())
    results = _collection.query(
        query_embeddings=[vector],
        n_results=k,
    )
    docs = results["documents"][0] if results["documents"] else []
    logger.debug("Retrieved %d relevant memories for query", len(docs))
    return docs


async def store_document_chunk(
    chunk: str, doc_id: str, doc_name: str, chunk_index: int
) -> None:
    """Store a document chunk (for RAG) in a separate ChromaDB collection."""
    doc_collection = _client.get_or_create_collection(
        name="documents",
        metadata={"hnsw:space": "cosine"},
    )
    vector = await embed(chunk)
    doc_collection.add(
        ids=[f"{doc_id}_{chunk_index}"],
        embeddings=[vector],
        documents=[chunk],
        metadatas=[{"doc_id": doc_id, "doc_name": doc_name, "chunk_index": chunk_index}],
    )
    logger.debug("Stored chunk %d of doc '%s' (id=%s)", chunk_index, doc_name, doc_id)


async def retrieve_from_documents(query: str, top_k: int = MEMORY_TOP_K) -> list[dict]:
    """Return the most relevant document chunks for a query."""
    try:
        doc_collection = _client.get_or_create_collection(
            name="documents",
            metadata={"hnsw:space": "cosine"},
        )
        if doc_collection.count() == 0:
            logger.debug("Document collection is empty — no RAG chunks to retrieve")
            return []
        vector = await embed(query)
        k = min(top_k, doc_collection.count())
        results = doc_collection.query(
            query_embeddings=[vector],
            n_results=k,
        )
        chunks = []
        for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
            chunks.append({"text": doc, "doc_name": meta.get("doc_name", "")})
        logger.debug("Retrieved %d document chunks", len(chunks))
        return chunks
    except Exception as e:
        logger.error("Failed to retrieve document chunks: %s", e)
        return []
