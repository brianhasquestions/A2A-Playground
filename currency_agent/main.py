"""Currency conversion specialist agent.

Same wire protocol as weather_agent -- see the docstring there for why it's
hand-rolled instead of using SDK internals directly.
"""

import re
import time
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

AGENT_NAME = "currency-agent"
PORT = 9002

app = FastAPI(title=AGENT_NAME)

# Fake fixed rates (relative to USD) so the demo is deterministic and offline.
FAKE_RATES_TO_USD = {
    "usd": 1.0,
    "eur": 1.09,
    "gbp": 1.27,
    "jpy": 0.0064,
    "isk": 0.0073,
}

CONVERSION_PATTERN = re.compile(
    r"(?P<amount>[\d.,]+)\s*(?P<from>[a-zA-Z]{3})\s*(?:to|->|in)\s*"
    r"(?P<to>[a-zA-Z]{3})",
    re.IGNORECASE,
)


def build_agent_card() -> dict[str, Any]:
    return {
        "name": AGENT_NAME,
        "description": "Converts an amount from one currency to another.",
        "url": f"http://127.0.0.1:{PORT}/",
        "version": "1.0.0",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["text"],
        "defaultOutputModes": ["text"],
        "skills": [
            {
                "id": "convert_currency",
                "name": "Convert currency",
                "description": (
                    "Given an amount and two currency codes, returns the "
                    "converted amount."
                ),
                "tags": ["currency", "exchange rate", "finance"],
                "examples": ["Convert 100 USD to EUR"],
            }
        ],
    }


def handle_message(user_text: str) -> str:
    match = CONVERSION_PATTERN.search(user_text)
    if not match:
        return "Ask me to convert an amount, e.g. 'convert 100 USD to EUR'."

    amount = float(match.group("amount").replace(",", ""))
    src = match.group("from").lower()
    dst = match.group("to").lower()

    if src not in FAKE_RATES_TO_USD or dst not in FAKE_RATES_TO_USD:
        return f"I don't have a demo rate for {src.upper()} or {dst.upper()}."

    usd_value = amount * FAKE_RATES_TO_USD[src]
    converted = usd_value / FAKE_RATES_TO_USD[dst]
    return f"{amount:g} {src.upper()} ≈ {converted:.2f} {dst.upper()} (demo rate)."


def extract_text(message: dict[str, Any]) -> str:
    """Concatenate the text of every text part in an A2A message."""
    parts = message.get("parts", [])
    return " ".join(
        part.get("text", "")
        for part in parts
        if part.get("kind") == "text" or part.get("type") == "text"
    )


@app.get("/.well-known/agent-card.json")
def agent_card() -> JSONResponse:
    return JSONResponse(build_agent_card())


@app.post("/")
async def jsonrpc_endpoint(request: Request) -> JSONResponse:
    body = await request.json()
    rpc_id = body.get("id")
    method = body.get("method")

    if method != "message/send":
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "error": {
                    "code": -32601,
                    "message": f"Method '{method}' not supported",
                },
            }
        )

    params = body.get("params", {})
    message = params.get("message", {})
    reply_text = handle_message(extract_text(message))

    task = {
        "id": str(uuid.uuid4()),
        "contextId": message.get("contextId") or str(uuid.uuid4()),
        "status": {
            "state": "completed",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        },
        "artifacts": [
            {
                "artifactId": str(uuid.uuid4()),
                "name": "conversion_result",
                "parts": [{"kind": "text", "text": reply_text}],
            }
        ],
    }

    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": task})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT)
