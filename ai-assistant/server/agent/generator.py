"""
Response Generator — Builds Prompts & Streams Tokens from Ollama

This module handles the actual LLM interaction:
  1. build_system_prompt — combines role persona + accuracy rules + user profile
  2. build_rag_context   — formats memories + search results into context text
  3. stream_response     — opens an HTTP stream to Ollama and yields tokens one by one

For DeepSeek-R1 (REASONING_MODEL), it uses a 3-state machine to separate
<think>...</think> chain-of-thought from the actual answer:
  "before" → waiting for <think> tag (accumulating, not yielding)
  "inside" → streaming as thinking tokens
  "after"  → streaming as answer tokens

For vision (when image_b64 is provided), it adds the base64 image to the
Ollama message using the "images" field that llava models understand.
"""

import re
import json
from typing import AsyncGenerator
import httpx
from server.config import OLLAMA_BASE_URL, VISION_MODEL, get_logger
from server.agent.prompts import build_system_prompt, build_rag_context, SEARCH_QUERY_PROMPT

logger = get_logger(__name__)

# After accumulating this many chars with no <think> tag, assume no thinking block
# and stream directly (handles DeepSeek-R1 responses that skip reasoning).
_THINK_WAIT_CHARS = 80


def _model_uses_thinking(model_name: str) -> bool:
    """
    Whether this model wraps its reasoning in <think>...</think> tags.
    Only DeepSeek-R1 family does this. For all other models (qwen, llama, etc.)
    we stream tokens directly with no buffering delay.
    """
    name = (model_name or "").lower()
    return "deepseek-r1" in name or "deepseek_r1" in name


def _parse_thinking(raw: str) -> tuple[str, str]:
    """
    Extract <think>...</think> block from DeepSeek-R1 output.
    Returns (thinking_text, answer_text).
    If no <think> tag found, returns ("", raw).
    """
    match = re.search(r"<think>(.*?)</think>(.*)", raw, re.DOTALL)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    return "", raw.strip()


async def generate_search_query(question: str, model: str) -> str:
    """Ask the model to produce a short web search query for the question."""
    logger.debug("Generating search query for: '%s'", question[:80])
    prompt = SEARCH_QUERY_PROMPT.format(question=question)
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{OLLAMA_BASE_URL}/api/generate",
                json={"model": model, "prompt": prompt, "stream": False},
            )
            response.raise_for_status()
            query = response.json().get("response", question).strip()
            logger.debug("Generated search query: '%s'", query)
            return query
    except Exception as e:
        logger.warning("Search query generation failed, using original question: %s", e)
        return question


async def stream_response(
    message: str,
    model: str,
    role_prompt: str,
    user_profile: str,
    memories: list[str],
    search_results: list[dict],
    doc_chunks: list[dict],
    history: list[dict],
    image_b64: str | None = None,
) -> AsyncGenerator[dict, None]:
    """
    Build the full prompt and stream tokens from Ollama.

    Yields:
      { "type": "thinking_start" }
      { "type": "thinking",  "content": str }   — DeepSeek-R1 chain-of-thought
      { "type": "token",     "content": str }   — answer tokens
      { "type": "done",      "content": str, "thinking": str }
    """
    system_prompt = build_system_prompt(role_prompt, user_profile)

    all_memories = list(memories)
    if doc_chunks:
        all_memories += [f"[From document '{c['doc_name']}']: {c['text']}" for c in doc_chunks]

    context = build_rag_context(all_memories, search_results)

    messages: list[dict] = []
    if context:
        messages.append({
            "role": "user",
            "content": f"[CONTEXT — use this to ground your answer]\n{context}",
        })
        messages.append({
            "role": "assistant",
            "content": "Understood. I will use this context to answer accurately.",
        })

    messages.extend(history)

    # Build the current user message. If an image is attached, add it for vision models.
    user_msg: dict = {"role": "user", "content": message}
    if image_b64 and model == VISION_MODEL:
        user_msg["images"] = [image_b64]
        logger.debug("Image attached to user message for vision model")

    messages.append(user_msg)

    logger.debug(
        "Streaming: model=%s, vision=%s, system_len=%d, messages=%d",
        model, bool(image_b64), len(system_prompt), len(messages),
    )

    full_response = ""
    token_count = 0

    # ── DeepSeek-R1 thinking state machine ───────────────────────────────────
    # States: "before" | "inside" | "after"
    # "before" — have not yet seen <think> (or given up waiting)
    # "inside" — currently inside <think>...</think>
    # "after"  — past the </think> closing tag; remaining tokens are the answer
    # Only DeepSeek-R1 emits <think> tags. For qwen / llama / other models,
    # start in "after" state so tokens stream immediately (no buffering delay).
    thinking_state = "before" if _model_uses_thinking(model) else "after"

    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            async with client.stream(
                "POST",
                f"{OLLAMA_BASE_URL}/api/chat",
                json={
                    "model": model,
                    "messages": [{"role": "system", "content": system_prompt}] + messages,
                    "stream": True,
                },
            ) as resp:
                resp.raise_for_status()

                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        logger.debug("Skipping non-JSON Ollama line: %s", line[:60])
                        continue

                    token: str = chunk.get("message", {}).get("content", "")
                    full_response += token

                    # ── State machine for DeepSeek-R1 ─────────────────────
                    if thinking_state == "before":
                        if "<think>" in full_response:
                            thinking_state = "inside"
                            yield {"type": "thinking_start", "content": ""}
                            logger.debug("Thinking block started")
                            # Emit thinking content already buffered after <think>
                            after_open = full_response.split("<think>", 1)[1]
                            if "</think>" in after_open:
                                # Both tags arrived before we yielded anything — rare
                                think_text, answer_text = after_open.split("</think>", 1)
                                thinking_state = "after"
                                if think_text:
                                    yield {"type": "thinking", "content": think_text}
                                if answer_text:
                                    yield {"type": "token", "content": answer_text}
                                    token_count += 1
                            elif after_open:
                                yield {"type": "thinking", "content": after_open}

                        elif len(full_response) > _THINK_WAIT_CHARS:
                            # No <think> after threshold — model skipped thinking block.
                            # Switch to direct answer streaming and re-emit the buffered content.
                            logger.debug(
                                "No <think> after %d chars — streaming as answer directly",
                                len(full_response),
                            )
                            thinking_state = "after"
                            yield {"type": "token", "content": full_response}
                            token_count += 1
                        # else: still waiting — don't yield yet

                    elif thinking_state == "inside":
                        # Check if the closing tag appears in this specific token
                        if "</think>" in token:
                            think_part, answer_part = token.split("</think>", 1)
                            thinking_state = "after"
                            logger.debug("Thinking block ended")
                            if think_part:
                                yield {"type": "thinking", "content": think_part}
                            if answer_part:
                                yield {"type": "token", "content": answer_part}
                                token_count += 1
                        elif "</think>" in full_response:
                            # Safety net: tag was in a previous token but state wasn't updated.
                            thinking_state = "after"
                            if token:
                                yield {"type": "token", "content": token}
                                token_count += 1
                        else:
                            if token:
                                yield {"type": "thinking", "content": token}

                    else:  # thinking_state == "after"
                        if token:
                            yield {"type": "token", "content": token}
                            token_count += 1

                    if chunk.get("done"):
                        logger.debug("Ollama stream done signal received")
                        break

    except httpx.ConnectError as e:
        logger.error("Cannot connect to Ollama at %s: %s", OLLAMA_BASE_URL, e)
        raise ConnectionError(
            f"Cannot reach Ollama at {OLLAMA_BASE_URL}. "
            f"Is 'ollama serve' running? Error: {e}"
        )
    except httpx.ReadTimeout:
        logger.error("Ollama response timed out for model=%s", model)
        raise TimeoutError(f"Ollama timed out while generating with model '{model}'.")

    thinking, answer = _parse_thinking(full_response)
    logger.debug(
        "Stream complete: %d tokens, answer=%d chars, thinking=%d chars",
        token_count, len(answer), len(thinking),
    )
    yield {"type": "done", "content": answer, "thinking": thinking}
