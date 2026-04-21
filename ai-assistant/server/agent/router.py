"""
Query Router — Decides Which Model & Features to Use

After the classifier categorizes a user message (e.g., "factual", "creative"),
the router returns a config dict that tells the agent pipeline:
  - which LLM model to call
  - whether to run a web search first
  - whether to retrieve relevant document chunks (RAG)
  - whether to verify the response for accuracy

Routing table:
  simple_chat → CHAT_MODEL,      no search, no RAG, no verification (fast path)
  factual     → REASONING_MODEL, web search ON, verification ON (most thorough)
  reasoning   → REASONING_MODEL, RAG ON, verification ON
  personal    → CHAT_MODEL,      RAG ON (retrieves user memories for personalization)
  creative    → CHAT_MODEL,      no RAG, no verification (free-form creative output)

If an image is attached, graph.py overrides the model to VISION_MODEL regardless of
what the router returns.
"""

from server.config import (
    REASONING_MODEL, CHAT_MODEL,
    QUERY_SIMPLE, QUERY_FACTUAL, QUERY_REASONING, QUERY_PERSONAL, QUERY_CREATIVE,
    ACCURACY_MODE, WEB_SEARCH_ENABLED,
)


def route(query_type: str) -> dict:
    """
    Map a query type to a feature config dict.

    Returns:
        {
            "model":            str,   # Ollama model name
            "use_search":       bool,  # Run DuckDuckGo web search?
            "use_rag":          bool,  # Retrieve from ChromaDB?
            "use_verification": bool,  # Verify factual claims?
            "use_memory":       bool,  # Retrieve user memories & profile?
        }
    """
    # Default config: fast model, RAG on, memory on, everything else off
    base = {
        "model": CHAT_MODEL,
        "use_search": False,
        "use_rag": True,
        "use_verification": False,
        "use_memory": True,
    }

    if query_type == QUERY_SIMPLE:
        # Casual chat — no need for RAG overhead
        return {**base, "use_rag": False}

    if query_type == QUERY_FACTUAL:
        # Facts need the heavy reasoning model + web search + verification
        return {
            **base,
            "model": REASONING_MODEL,
            "use_search": WEB_SEARCH_ENABLED,
            "use_verification": ACCURACY_MODE,
        }

    if query_type == QUERY_REASONING:
        # Complex analysis — reasoning model + RAG (no web search unless factual too)
        return {
            **base,
            "model": REASONING_MODEL,
            "use_verification": ACCURACY_MODE,
        }

    if query_type == QUERY_PERSONAL:
        # Personal questions — retrieve user memories for context
        return {**base, "use_rag": True}

    if query_type == QUERY_CREATIVE:
        # Creative writing — no RAG or verification (let the model be free)
        return {**base, "use_rag": False, "use_verification": False}

    # Fallback: use the default config
    return base
