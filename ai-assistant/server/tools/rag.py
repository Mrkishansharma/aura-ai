from server.memory.semantic_memory import retrieve_relevant, retrieve_from_documents
from server.config import MEMORY_TOP_K


async def retrieve_context(query: str) -> dict:
    """
    Retrieve relevant memories and document chunks for a given query.
    Returns a dict with 'memories' and 'doc_chunks'.
    """
    memories = await retrieve_relevant(query, top_k=MEMORY_TOP_K)
    doc_chunks = await retrieve_from_documents(query, top_k=MEMORY_TOP_K)
    return {"memories": memories, "doc_chunks": doc_chunks}
