"""
Web Search — DuckDuckGo Integration (Free, No API Key)

When a query is classified as "factual", the agent pipeline:
  1. Generates a short search query from the user's question
  2. Calls search_web() which hits DuckDuckGo via the duckduckgo-search library
  3. Returns up to MAX_SEARCH_RESULTS results, each with title, body, and href
  4. These results are injected into the LLM prompt as context
  5. The verifier then checks the response's claims against these results

Completely free — no API key, no account, no rate limits (for personal use).
Can be disabled with WEB_SEARCH_ENABLED=false in .env.
"""

from duckduckgo_search import DDGS
from server.config import MAX_SEARCH_RESULTS, WEB_SEARCH_ENABLED, get_logger

logger = get_logger(__name__)


def search_web(query: str, max_results: int = MAX_SEARCH_RESULTS) -> list[dict]:
    """
    Search DuckDuckGo and return a list of result dicts with keys:
    title, body, href.
    Returns empty list if web search is disabled or query fails.
    """
    if not WEB_SEARCH_ENABLED:
        logger.debug("Web search is disabled — skipping")
        return []

    logger.info("Web search: '%s' (max_results=%d)", query, max_results)
    try:
        results = DDGS().text(query, max_results=max_results)
        result_list = list(results) if results else []
        logger.info("Web search returned %d results", len(result_list))
        return result_list
    except Exception as e:
        logger.warning("Web search failed for query '%s': %s", query, e)
        return []


def format_results_for_prompt(results: list[dict]) -> str:
    """Format search results into a readable string for injection into a prompt."""
    if not results:
        return ""
    lines = []
    for i, r in enumerate(results, 1):
        lines.append(f"[{i}] {r.get('title', '')}\n{r.get('body', '')}\nURL: {r.get('href', '')}")
    return "\n\n".join(lines)
