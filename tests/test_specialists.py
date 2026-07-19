"""Weather and currency specialists: agent cards + A2A message/send wire."""

import uuid

from fastapi.testclient import TestClient


def _message_send(text: str) -> dict:
    return {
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


def _artifact_text(task: dict) -> str:
    return " ".join(
        part["text"]
        for artifact in task.get("artifacts", [])
        for part in artifact.get("parts", [])
        if "text" in part
    )


def test_weather_card_advertises_skill(weather):
    card = TestClient(weather.app).get(
        "/.well-known/agent-card.json"
    ).json()
    assert card["name"] == "weather-agent"
    assert any(s["id"] == "get_weather" for s in card["skills"])


def test_weather_lookup(weather):
    assert "27" in weather.handle_message("what's the weather in Tokyo?")
    assert "don't have weather data" in weather.handle_message("Atlantis")


def test_weather_jsonrpc_roundtrip(weather):
    body = TestClient(weather.app).post(
        "/", json=_message_send("weather in Lisbon")
    ).json()
    assert "Lisbon" in _artifact_text(body["result"])


def test_currency_conversion_math(currency):
    # 100 USD -> EUR at the demo rate (1.09 USD per EUR).
    reply = currency.handle_message("convert 100 USD to EUR")
    assert "EUR" in reply and "91.74" in reply


def test_currency_unknown_prompt(currency):
    assert "convert" in currency.handle_message("hello there").lower()


def test_unknown_method_returns_jsonrpc_error(currency):
    body = TestClient(currency.app).post(
        "/", json={"jsonrpc": "2.0", "id": "1", "method": "tasks/cancel"}
    ).json()
    assert body["error"]["code"] == -32601
