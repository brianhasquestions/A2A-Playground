"""Weather specialist agent.

Exposes:
  GET  /.well-known/agent-card.json   -> Agent Card (discovery)
  POST /                              -> JSON-RPC 2.0 endpoint, "message/send"

This is a deliberately minimal, dependency-light implementation of the A2A
wire protocol (Agent Card + JSON-RPC message/send -> Task with an artifact).
It doesn't use the official a2a-sdk's internals directly because that package
is mid-refactor right now; the wire format below is the stable, documented
part of the spec, so this will interoperate with any real A2A client
regardless of which SDK version they're running.
"""

import time
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

AGENT_NAME = "weather-agent"
PORT = 9001

app = FastAPI(title=AGENT_NAME)

# A tiny fake "database" so the demo runs fully offline and deterministically.
FAKE_WEATHER = {
    "tokyo": {"condition": "Partly cloudy", "temp_c": 27},
    "lisbon": {"condition": "Sunny", "temp_c": 31},
    "reykjavik": {"condition": "Light rain", "temp_c": 11},
    "cape town": {"condition": "Windy", "temp_c": 18},
}


def build_agent_card() -> dict[str, Any]:
    """Public metadata describing what this agent can do and how to reach it.

    Served at the well-known discovery path.
    """
    return {
        "name": AGENT_NAME,
        "description": "Provides current weather conditions for a named city.",
        "url": f"http://127.0.0.1:{PORT}/",
        "version": "1.0.0",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["text"],
        "defaultOutputModes": ["text"],
        "skills": [
            {
                "id": "get_weather",
                "name": "Get current weather",
                "description": (
                    "Given a city name, returns current conditions "
                    "and temperature."
                ),
                "tags": ["weather", "forecast"],
                "examples": ["What's the weather like in Tokyo?"],
            }
        ],
    }


def handle_message(user_text: str) -> str:
    """The actual 'agent' logic.

    In a real agent this might call an LLM and/or a weather API; here it's a
    lookup so the demo is self-contained.
    """
    lowered = user_text.lower()
    for city, info in FAKE_WEATHER.items():
        if city in lowered:
            return f"{city.title()}: {info['condition']}, {info['temp_c']}°C."
    return (
        "I don't have weather data for that city in this demo, "
        "but I handle weather queries."
    )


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
                "name": "weather_report",
                "parts": [{"kind": "text", "text": reply_text}],
            }
        ],
    }

    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": task})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT)
