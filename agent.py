"""The agent: Claude answers a question by calling our search_policy tool.

The loop, in plain terms:
  1. Send Claude the question plus a description of the search_policy tool.
  2. If Claude asks to search, we run the search and send the results back.
  3. Repeat until Claude writes a final answer (or hits the search limit).
"""

import re

import config
from retrieval import search

NO_ANSWER = "The policy doesn't answer this question."

SYSTEM_PROMPT = f"""You answer questions about one insurance policy document (a Product Disclosure Statement).

Rules:
1. Answer ONLY using text returned by the search_policy tool. Never use outside knowledge about insurance, even if you are confident.
2. Always search before answering. If the first results don't fully answer the question, search again with different words. For questions about cover, also search for the related exclusions, limits and excesses.
3. Cite the page for every fact, inline, like (p. 12). Use the page numbers shown in the search results.
4. If the search results don't answer the question, reply with exactly: "{NO_ANSWER}" and then suggest contacting the insurer. Don't guess.
5. Write in plain English and keep it short. Mention any relevant exclusions, limits or excesses you found.
6. This is general information about the document, not advice. Don't tell the person what they should do about their own situation."""

SEARCH_TOOL = {
    "name": "search_policy",
    "description": (
        "Search the insurance policy document. Returns the most relevant passages, "
        "each labelled with its chunk id and page number."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "What to look for, e.g. 'hail damage' or 'unlicensed driver exclusion'.",
            }
        },
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": True,  # guarantees Claude's tool input always matches the schema
}


def format_results(results):
    """Turn search results into the text Claude sees: '[chunk_id | page X] text'."""
    return "\n\n".join(f"[{r['id']} | page {r['page']}] {r['text']}" for r in results)


def cited_pages(answer):
    """Find page numbers cited in the answer, e.g. '(p. 12)' or '(pp. 12, 14)'."""
    pages = set()
    for citation in re.findall(r"\(pp?\.[^)]*\)", answer):
        pages.update(int(n) for n in re.findall(r"\d+", citation))
    return sorted(pages)


def call_claude(client, messages, allow_tools=True):
    """One request to Claude. `allow_tools=False` makes Claude write a text answer."""
    return client.beta.messages.create(
        model=config.MODEL,
        max_tokens=config.MAX_TOKENS,
        system=SYSTEM_PROMPT,
        tools=[SEARCH_TOOL],
        tool_choice={"type": "auto"} if allow_tools else {"type": "none"},
        output_config={"effort": config.EFFORT},
        messages=messages,
        # If a safety check declines the request, the API retries it on a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )


def run_agent(client, index, question):
    """Answer one question. Returns a dict with the answer, sources, steps and cited pages."""
    messages = [{"role": "user", "content": question}]
    steps = []
    retrieved = {}        # chunk id -> chunk, for everything any search returned
    searches_done = 0
    reminded = False
    answer = None

    for _ in range(config.MAX_AGENT_STEPS + 3):  # hard cap on round trips, as a safety net
        out_of_searches = searches_done >= config.MAX_AGENT_STEPS
        response = call_claude(client, messages, allow_tools=not out_of_searches)
        # Keep Claude's whole reply (including its thinking) in the conversation.
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "refusal":
            answer = "Sorry, I can't help with that question."
            steps.append("Declined by safety check")
            break

        tool_calls = [b for b in response.content if b.type == "tool_use"]

        if not tool_calls:
            # Guard: never accept an answer that wasn't based on a search.
            if searches_done == 0 and not reminded:
                reminded = True
                steps.append("Answered without searching -> asked to search first")
                messages.append({"role": "user", "content": "Use search_policy before answering."})
                continue
            answer = "\n".join(b.text for b in response.content if b.type == "text").strip()
            steps.append("Answered")
            break

        # Run each search Claude asked for, and send all results back in one message.
        tool_results = []
        for call in tool_calls:
            if searches_done >= config.MAX_AGENT_STEPS:
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": "Search limit reached.",
                    "is_error": True,
                })
                continue
            query = call.input["query"]
            results = search(index, query)
            searches_done += 1
            for r in results:
                retrieved[r["id"]] = r
            pages = ", ".join(str(p) for p in sorted({r["page"] for r in results}))
            steps.append(f"Searched: '{query}' -> pages {pages}")
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": format_results(results),
            })

        if searches_done >= config.MAX_AGENT_STEPS:
            steps.append(f"Search limit ({config.MAX_AGENT_STEPS}) reached -> asked to answer")
            tool_results.append({
                "type": "text",
                "text": "You've used all your searches. Answer now using only the results above.",
            })
        messages.append({"role": "user", "content": tool_results})

    if answer is None:
        answer = "Sorry, something went wrong while answering. Please try again."
        steps.append("Stopped: too many round trips")

    pages = cited_pages(answer)
    sources = [c for c in retrieved.values() if c["page"] in pages]
    sources.sort(key=lambda c: (c["page"], c["id"]))
    # A cited page that no search returned is a warning sign: Claude may have made it up.
    unsupported = [p for p in pages if p not in {c["page"] for c in retrieved.values()}]
    if unsupported:
        steps.append(f"Warning: cited page(s) {unsupported} never appeared in search results")

    return {
        "answer": answer,
        "sources": sources,
        "steps": steps,
        "cited_pages": pages,
        "unsupported_pages": unsupported,
    }
