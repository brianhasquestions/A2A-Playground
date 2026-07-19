"""Concierge: deterministic keyword routing and the mocked Claude router."""

import sys
import types
from dataclasses import dataclass, field

CARDS = [
    {"name": "weather-agent",
     "description": "weather",
     "skills": [{"name": "w", "tags": ["weather", "forecast"],
                 "description": "weather"}]},
    {"name": "currency-agent",
     "description": "currency",
     "skills": [{"name": "c", "tags": ["currency", "exchange rate"],
                 "description": "currency"}]},
]


def test_skill_matches(concierge):
    weather_skill = CARDS[0]["skills"][0]
    assert concierge.skill_matches("weather in Tokyo", weather_skill)
    assert not concierge.skill_matches("hello there", weather_skill)


def test_keyword_pick_routes_by_tag(concierge):
    picked = concierge.keyword_pick("what's the weather in Tokyo?", CARDS)
    assert [c["name"] for c in picked] == ["weather-agent"]


def test_keyword_pick_no_match(concierge):
    assert concierge.keyword_pick("tell me a joke", CARDS) == []


@dataclass
class _Block:
    type: str
    name: str = ""
    input: dict = field(default_factory=dict)


@dataclass
class _Response:
    content: list
    stop_reason: str = "tool_use"


def test_llm_pick_uses_route_tool(concierge, monkeypatch):
    class FakeMessages:
        def create(self, **kwargs):
            # A paraphrase keyword-matching would miss -> currency-agent.
            return _Response(content=[
                _Block("tool_use", name="route",
                       input={"agents": ["currency-agent"]})
            ])

    class FakeClient:
        def __init__(self, *a, **k):
            self.messages = FakeMessages()

    module = types.ModuleType("anthropic")
    module.Anthropic = FakeClient
    monkeypatch.setitem(sys.modules, "anthropic", module)

    picked = concierge.llm_pick("swap 50 quid into dollars", CARDS)
    assert [c["name"] for c in picked] == ["currency-agent"]
