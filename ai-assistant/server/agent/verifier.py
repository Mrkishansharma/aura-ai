"""
Response Verifier — Checks Factual Claims for Accuracy

After the model generates a response, the verifier:
  1. Extracts factual claims using the CHAT_MODEL (e.g. "Python was released in 1991")
  2. Checks each claim against web search results using keyword matching
  3. Assigns a confidence level based on the % of claims supported:
       high      — 90%+ claims supported
       medium    — 60-90% supported
       low       — 30-60% supported
       uncertain — <30% supported or no sources to check against

This is a heuristic check (keyword overlap, not semantic) — fast but imperfect.
The confidence badge is shown in the UI so the user knows when to double-check.
"""

import httpx
from server.config import (
    OLLAMA_BASE_URL, CHAT_MODEL,
    CONFIDENCE_HIGH, CONFIDENCE_MEDIUM, CONFIDENCE_LOW, CONFIDENCE_UNCERTAIN,
    get_logger,
)
from server.agent.prompts import CLAIM_EXTRACTOR_PROMPT

logger = get_logger(__name__)


async def _call_model(prompt: str) -> str:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={"model": CHAT_MODEL, "prompt": prompt, "stream": False},
        )
        response.raise_for_status()
        return response.json().get("response", "").strip()


async def extract_claims(response_text: str) -> list[str]:
    """Extract factual claims from the response text."""
    logger.debug("Extracting claims from response (%d chars)", len(response_text))
    prompt = CLAIM_EXTRACTOR_PROMPT.format(response=response_text)
    output = await _call_model(prompt)

    if output.strip().upper() == "NONE" or not output.strip():
        logger.debug("No factual claims found in response")
        return []

    claims = [
        line.lstrip("- ").strip()
        for line in output.splitlines()
        if line.strip().startswith("-")
    ]
    logger.debug("Extracted %d claims", len(claims))
    return claims


def _check_claim_against_sources(claim: str, sources: list[dict]) -> bool:
    """
    Naively check if any source body contains key words from the claim.
    This is a heuristic — not a semantic check — but it's fast and local.
    """
    if not sources:
        return False

    claim_words = set(claim.lower().split())
    stop = {"the", "a", "an", "is", "are", "was", "were", "in", "of", "to", "and", "or", "it"}
    claim_words -= stop

    if not claim_words:
        return False

    for source in sources:
        source_text = (source.get("body", "") + " " + source.get("title", "")).lower()
        matched = sum(1 for w in claim_words if w in source_text)
        if matched / len(claim_words) >= 0.5:
            return True
    return False


async def verify_response(
    response_text: str,
    search_results: list[dict],
) -> dict:
    """
    Verify factual claims in a response against search results.
    Returns:
      {
        "confidence": "high" | "medium" | "low" | "uncertain",
        "claims": [ {"claim": str, "supported": bool}, ... ]
      }
    """
    claims = await extract_claims(response_text)

    if not claims:
        logger.debug("No claims to verify — assigning high confidence")
        return {"confidence": CONFIDENCE_HIGH, "claims": []}

    if not search_results:
        logger.debug("Claims exist but no search results to verify against — uncertain confidence")
        return {"confidence": CONFIDENCE_UNCERTAIN, "claims": [{"claim": c, "supported": False} for c in claims]}

    verified = []
    for claim in claims:
        supported = _check_claim_against_sources(claim, search_results)
        verified.append({"claim": claim, "supported": supported})

    total = len(verified)
    supported_count = sum(1 for v in verified if v["supported"])
    ratio = supported_count / total if total > 0 else 0

    if ratio >= 0.9:
        confidence = CONFIDENCE_HIGH
    elif ratio >= 0.6:
        confidence = CONFIDENCE_MEDIUM
    elif ratio >= 0.3:
        confidence = CONFIDENCE_LOW
    else:
        confidence = CONFIDENCE_UNCERTAIN

    logger.info("Verification: %d/%d claims supported → confidence=%s", supported_count, total, confidence)
    return {"confidence": confidence, "claims": verified}
