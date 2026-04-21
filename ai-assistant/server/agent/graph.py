"""
Agent Pipeline Orchestrator — The Heart of AURA

This is the main pipeline that processes every user message. It runs these 11 steps:

  1. Save user message to DB
  2. Classify the query (simple_chat / factual / reasoning / personal / creative)
  3. Route to the right model & feature set (search? RAG? verification?)
  4. Retrieve context (conversation history + semantic memories + document chunks + user profile)
  5. Web search (DuckDuckGo, if the router enables it for this query type)
  6. Load the active persona/role (system prompt)
  7. Stream the response from Ollama token-by-token (with DeepSeek-R1 thinking extraction)
  8. Verify accuracy (extract factual claims, check against search results)
  9. Save assistant message + metadata to DB
 10. Background task: extract new facts from conversation → update user profile
 11. Yield the final "done" event with all metadata

If an image is attached (image_b64), the model is automatically overridden to
the VISION_MODEL (llava:7b) regardless of what the router chose.

All steps yield SSE-style events to the caller, which streams them to the frontend.
"""

import asyncio
from typing import AsyncGenerator
from server.config import get_logger, VISION_MODEL
from server.agent.classifier import classify_query
from server.agent.router import route
from server.agent.generator import generate_search_query, stream_response
from server.agent.verifier import verify_response
from server.memory.manager import get_context_for_query, post_conversation_processing
from server.memory.conversation_store import add_message, get_conversation
from server.roles.manager import get_role, get_default_role
from server.tools.web_search import search_web

logger = get_logger(__name__)


async def run_agent(
    message: str,
    conversation_id: str,
    role_id: int | None = None,
    image_b64: str | None = None,
) -> AsyncGenerator[dict, None]:
    """
    Main agent pipeline. Yields NDJSON events to the caller:

      { "type": "status",   "content": str }
      { "type": "thinking", "content": str }
      { "type": "token",    "content": str }
      { "type": "done",     "content": str, "confidence": str,
        "sources": list, "model_used": str, "thinking": str }
      { "type": "error",    "content": str }
    """
    try:
        logger.info(
            "Agent run: conversation_id=%s, role_id=%s, msg_len=%d, has_image=%s",
            conversation_id, role_id, len(message), bool(image_b64),
        )

        # ── 1. Save user message ──────────────────────────────────────────
        add_message(conversation_id, role="user", content=message)
        logger.debug("User message saved")

        # ── 2. Classify ───────────────────────────────────────────────────
        yield {"type": "status", "content": "Classifying query..."}
        query_type = await classify_query(message)
        logger.info("Query type: %s", query_type)

        # ── 3. Route ──────────────────────────────────────────────────────
        config = route(query_type)
        model = config["model"]

        # If an image is attached, override model to the vision model
        if image_b64:
            model = VISION_MODEL
            logger.info("Image attached — overriding model to vision model: %s", model)

        logger.info(
            "Routing: model=%s, use_search=%s, use_rag=%s, use_verification=%s",
            model, config["use_search"], config["use_rag"], config["use_verification"],
        )

        # ── 4. Retrieve context ───────────────────────────────────────────
        yield {"type": "status", "content": "Retrieving context..."}
        context = await get_context_for_query(conversation_id, message)
        memories    = context["memories"]
        doc_chunks  = context["doc_chunks"]
        profile     = context["profile"]
        history     = context["history"]
        logger.debug(
            "Context: %d memories, %d doc_chunks, %d history msgs",
            len(memories), len(doc_chunks), len(history),
        )

        # Remove the current user message from history (already the current turn)
        history = [h for h in history if not (h["role"] == "user" and h["content"] == message)]

        # ── 5. Web search (if needed and no image) ────────────────────────
        search_results = []
        if config["use_search"] and not image_b64:
            yield {"type": "status", "content": "Searching the web..."}
            search_query = await generate_search_query(message, model)
            yield {"type": "status", "content": f"Searching: '{search_query}'"}
            logger.info("Web search: '%s'", search_query)
            search_results = search_web(search_query)
            logger.info("Web search: %d results", len(search_results))

        # ── 6. Load role ──────────────────────────────────────────────────
        role = None
        if role_id:
            role = get_role(role_id)
        if not role:
            convo = get_conversation(conversation_id)
            if convo and convo.role_id:
                role = get_role(convo.role_id)
        if not role:
            role = get_default_role()

        role_prompt = role.system_prompt if role else ""
        logger.debug("Active role: %s", role.name if role else "none")

        # ── 7. Generate (stream) ──────────────────────────────────────────
        status_msg = f"Analyzing image with {model}..." if image_b64 else f"Thinking with {model}..."
        yield {"type": "status", "content": status_msg}
        logger.info("Generating response: model=%s", model)

        full_answer = ""
        thinking = ""

        async for event in stream_response(
            message=message,
            model=model,
            role_prompt=role_prompt,
            user_profile=profile,
            memories=memories,
            search_results=search_results,
            doc_chunks=doc_chunks,
            history=history,
            image_b64=image_b64,
        ):
            etype = event["type"]

            if etype == "thinking_start":
                yield {"type": "status", "content": "Reasoning..."}

            elif etype == "thinking":
                thinking += event["content"]
                yield event

            elif etype == "token":
                full_answer += event["content"]
                yield event

            elif etype == "done":
                full_answer = event["content"]
                thinking    = event.get("thinking", "")

        logger.info(
            "Generation done: answer=%d chars, thinking=%d chars",
            len(full_answer), len(thinking),
        )

        # ── 8. Verify (skip when image was involved — no search results) ──
        confidence = None
        if config["use_verification"] and full_answer and not image_b64:
            yield {"type": "status", "content": "Verifying accuracy..."}
            verification = await verify_response(full_answer, search_results)
            confidence   = verification["confidence"]
            logger.info(
                "Verification: confidence=%s, claims=%d",
                confidence, len(verification.get("claims", [])),
            )

        # ── 9. Save assistant message ─────────────────────────────────────
        sources_list = [r.get("href", "") for r in search_results] if search_results else None
        add_message(
            conversation_id,
            role="assistant",
            content=full_answer,
            model_used=model,
            confidence=confidence,
            sources=sources_list,
            thinking=thinking or None,
        )
        logger.debug("Assistant message saved")

        # ── 10. Background fact extraction ────────────────────────────────
        asyncio.create_task(post_conversation_processing(conversation_id))

        # ── 11. Done event ────────────────────────────────────────────────
        yield {
            "type": "done",
            "content": full_answer,
            "confidence": confidence,
            "sources": sources_list or [],
            "model_used": model,
            "thinking": thinking,
            "query_type": query_type,
        }
        logger.info("Agent run complete: conversation_id=%s", conversation_id)

    except Exception as exc:
        logger.exception("Agent run failed: %s", exc)
        yield {"type": "error", "content": str(exc)}
