"""Concierge agent, powered by Claude.

On startup it fetches the Agent Card from each known specialist (A2A
"discovery"). For each user query it decides which specialist(s) should
handle it, sends them an A2A message/send request, and combines the results.

The routing decision is the part that's now a *real* agent:

  * With an ``ANTHROPIC_API_KEY`` set, a Claude call reads the discovered
    skills and picks the agent(s) to invoke — so it handles paraphrases and
    intent ("how warm is it in Lisbon?", "swap 50 quid into dollars") that
    keyword matching would miss.

  * With no key, it falls back to the original deterministic keyword matcher
    so the demo still runs fully offline.

Either way the A2A wiring — discovery, message/send, task/artifact parsing —
is identical; only the router's brain changes.

Run the two specialist servers first, then run this interactively:
    python weather_agent/main.py       # terminal 1
    python currency_agent/main.py      # terminal 2
    python concierge/main.py           # terminal 3

Environment:
    ANTHROPIC_API_KEY   enables Claude-powered routing.
    A2A_MODEL           model id to use (default: claude-opus-4-8).
"""

import asyncio
import sys
import uuid
from typing import Any

import httpx

from a2a.config import get_api_key, get_model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SPECIALIST_URLS = [
    "http://127.0.0.1:9001",  # weather_agent
    "http://127.0.0.1:9002",  # currency_agent
]
MODEL = get_model()


async def discover(client: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    resp = await client.get(f"{base_url}/.well-known/agent-card.json")
    resp.raise_for_status()
    card = resp.json()
    card["_base_url"] = base_url
    return card


async def discover_all(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    return await asyncio.gather(
        *(discover(client, url) for url in SPECIALIST_URLS)
    )


# --------------------------------------------------------------------------- #
# Routing brains
# --------------------------------------------------------------------------- #
def skill_matches(query: str, skill: dict[str, Any]) -> bool:
    """Deterministic keyword routing for a single advertised skill."""
    lowered = query.lower()
    tags = skill.get("tags", [])
    haystack = " ".join(tags) + " " + skill.get("description", "")
    if any(tag in lowered for tag in tags):
        return True
    return "convert" in lowered and "currency" in haystack


def keyword_pick(
    query: str, cards: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    matches = []
    for card in cards:
        if any(
            skill_matches(query, skill) for skill in card.get("skills", [])
        ):
            matches.append(card)
    return matches


def describe_catalog(cards: list[dict[str, Any]]) -> str:
    lines = []
    for card in cards:
        skills = "; ".join(
            f"{s['name']} ({', '.join(s.get('tags', []))})"
            for s in card.get("skills", [])
        )
        lines.append(f"- {card['name']}: {card.get('description', '')} "
                     f"Skills: {skills}")
    return "\n".join(lines)


def llm_pick(
    query: str, cards: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Ask Claude which specialist(s) should handle the query."""
    import anthropic

    client = anthropic.Anthropic(api_key=get_api_key())
    names = [card["name"] for card in cards]
    tool = {
        "name": "route",
        "description": (
            "Report which specialist agents should handle the user's query, "
            "based on their advertised skills. Return an empty list if none "
            "are relevant."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "agents": {
                    "type": "array",
                    "items": {"type": "string", "enum": names},
                }
            },
            "required": ["agents"],
            "additionalProperties": False,
        },
    }
    system = (
        "You route a user query to zero or more specialist agents by reading "
        "their advertised skills. Only pick an agent whose skills genuinely "
        "fit the query. Available agents:\n" + describe_catalog(cards)
    )
    response = client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=system,
        tools=[tool],
        tool_choice={"type": "tool", "name": "route"},
        messages=[{"role": "user", "content": query}],
    )
    chosen: list[str] = []
    for block in response.content:
        if block.type == "tool_use" and block.name == "route":
            chosen = block.input.get("agents", [])
    return [card for card in cards if card["name"] in chosen]


async def pick_specialists(
    query: str, cards: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if get_api_key():
        # The Claude SDK call is synchronous; run it off the event loop.
        return await asyncio.to_thread(llm_pick, query, cards)
    return keyword_pick(query, cards)


# --------------------------------------------------------------------------- #
# A2A dispatch
# --------------------------------------------------------------------------- #
async def send_message(
    client: httpx.AsyncClient, card: dict[str, Any], text: str
) -> str:
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": str(uuid.uuid4()),
                "parts": [{"kind": "text", "text": text}],
            }
        },
    }
    resp = await client.post(card["_base_url"] + "/", json=payload)
    resp.raise_for_status()
    body = resp.json()

    if "error" in body:
        return f"[{card['name']} error: {body['error']['message']}]"

    task = body["result"]
    texts = []
    for artifact in task.get("artifacts", []):
        for part in artifact.get("parts", []):
            if "text" in part:
                texts.append(part["text"])
    return " ".join(texts) if texts else "[no response text]"


async def handle_query(
    client: httpx.AsyncClient, cards: list[dict[str, Any]], query: str
) -> None:
    matches = await pick_specialists(query, cards)
    if not matches:
        print(
            "Concierge: I couldn't match that to weather or currency "
            "conversion in this demo."
        )
        return

    results = await asyncio.gather(
        *(send_message(client, card, query) for card in matches)
    )
    for card, result in zip(matches, results):
        print(f"[{card['name']}] {result}")


async def main() -> None:
    async with httpx.AsyncClient(timeout=30.0) as client:
        print("Discovering specialist agents...")
        cards = await discover_all(client)
        for card in cards:
            skills = ", ".join(s["name"] for s in card.get("skills", []))
            print(
                f"  found {card['name']!r} at {card['_base_url']} "
                f"— skills: {skills}"
            )

        brain = "Claude" if get_api_key() else "keywords"
        print(f"\nConcierge ready (routing brain: {brain}). Try things like:")
        print("  What's the weather in Tokyo?")
        print("  Convert 100 USD to EUR")
        print("  (type 'quit' to exit)\n")

        while True:
            query = await asyncio.to_thread(input, "You: ")
            if query.strip().lower() in {"quit", "exit"}:
                break
            if not query.strip():
                continue
            await handle_query(client, cards, query)


if __name__ == "__main__":
    asyncio.run(main())
