"""
Prompt Templates — All System Prompts & LLM Instructions

This file contains every prompt template used by the agent pipeline:
  ACCURACY_RULES          — rules injected into every system prompt to prevent hallucination
  CLASSIFIER_PROMPT       — categorizes user messages into 5 query types
  CLAIM_EXTRACTOR_PROMPT  — extracts factual claims from a response (for verification)
  FACT_EXTRACTOR_PROMPT   — extracts memorable facts about the user (for memory/profile)
  PROFILE_SUMMARY_PROMPT  — synthesizes extracted facts into a concise user profile
  SEARCH_QUERY_PROMPT     — converts a user question into a short web search query

And two builder functions:
  build_system_prompt() — combines role + accuracy rules + user profile into one system prompt
  build_rag_context()   — formats memories + search results into context text for the LLM
"""

ACCURACY_RULES = """
ACCURACY RULES — follow these strictly at all times:
1. NEVER invent facts, statistics, dates, names, quotes, or URLs.
2. If you are not confident, say "I'm not sure — want me to search for this?"
3. Clearly distinguish:
   - Things you know for certain → state directly
   - Things you think are probably true → prefix with "I believe..." or "I think..."
   - Things you don't know → "I don't know. Want me to search for that?"
4. For factual questions, show your reasoning step by step.
5. If a question is ambiguous, ask for clarification instead of guessing.
6. When sources are provided in context, base your answer ONLY on those sources.
   Do not add information beyond what the sources contain.
7. For medical, legal, or financial topics: always add a brief disclaimer recommending
   professional consultation.
8. Never make up references, book titles, or citations.
"""

CLASSIFIER_PROMPT = """Classify the user's message into exactly one of these categories:

- simple_chat: greetings, casual talk, jokes, opinions, "how are you", feelings check-ins
- factual: questions with specific factual answers (dates, statistics, definitions, current events)
- reasoning: complex decisions, comparisons, "should I", multi-step analysis, advice
- personal: anything about the user's personal life, emotions, relationships, feelings, memories
- creative: writing, stories, poems, brainstorming, roleplay, imagination

Message: "{message}"

Respond with ONLY the category name, nothing else."""

CLAIM_EXTRACTOR_PROMPT = """Extract every factual claim from this response as a simple list.
A factual claim is a specific statement that can be verified (dates, numbers, names, events, facts).
Do NOT include opinions, advice, or subjective statements.

Response: "{response}"

Output each claim on its own line starting with "- ". If there are no factual claims, output "NONE"."""

FACT_EXTRACTOR_PROMPT = """Extract important facts about the user from this conversation.
Only extract things that would be useful to remember for future conversations.
Examples: name, age, occupation, location, goals, preferences, relationships, life events.

Conversation:
{conversation}

Output each fact on its own line starting with "- ". If nothing new to extract, output "NONE"."""

PROFILE_SUMMARY_PROMPT = """Create a structured summary of the user based on these facts.
The summary will be used as context to personalize future responses.
Be concise. Only include what is clearly stated — do not infer or assume.

Facts:
{facts}

Write the summary in 3-5 sentences covering: who they are, their current situation, their goals,
and their communication preferences (if known)."""

SEARCH_QUERY_PROMPT = """Generate a concise web search query to find factual information needed
to answer this question. The query should be short (5-8 words) and specific.

Question: "{question}"

Output ONLY the search query, nothing else."""


def build_system_prompt(role_prompt: str, user_profile: str) -> str:
    parts = []
    if role_prompt:
        parts.append(role_prompt.strip())
    parts.append(ACCURACY_RULES.strip())
    if user_profile:
        parts.append(f"WHAT YOU KNOW ABOUT THIS USER:\n{user_profile.strip()}")
    return "\n\n".join(parts)


def build_rag_context(memories: list[str], search_results: list[dict]) -> str:
    parts = []
    if memories:
        parts.append("RELEVANT MEMORIES FROM PAST CONVERSATIONS:\n" +
                     "\n".join(f"- {m}" for m in memories))
    if search_results:
        formatted = []
        for r in search_results:
            formatted.append(f"Source: {r.get('href', 'unknown')}\n{r.get('body', '')}")
        parts.append("WEB SEARCH RESULTS:\n" + "\n\n".join(formatted))
    if not parts:
        return ""
    return "\n\n".join(parts)
