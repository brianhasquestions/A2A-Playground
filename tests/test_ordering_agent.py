"""Ordering agent: parsing, tool schema, tool execution + A2A handoff, and
the Claude tool-use loop (with the SDK mocked so no API key is needed)."""

import sys
import types
from dataclasses import dataclass, field

from fastapi.testclient import TestClient


# --- deterministic helpers -------------------------------------------------- #
def test_resolve_sku_matches_names_and_substrings(ordering, menu):
    assert ordering.resolve_sku("cheeseburger", menu) == "cheeseburger"
    assert ordering.resolve_sku("Chicken Sandwich", menu) == "chicken_sandwich"
    assert ordering.resolve_sku("shake", menu) == "milkshake"
    assert ordering.resolve_sku("sushi", menu) is None


def test_parse_add_quantity(ordering):
    assert ordering.parse_add("2 cheeseburger") == (2, "cheeseburger")
    assert ordering.parse_add("fries") == (1, "fries")


def test_tool_sku_enum_is_the_discovered_menu(ordering, menu):
    add = next(t for t in ordering.build_tools(menu) if t["name"] == "add_to_order")
    enum = add["input_schema"]["properties"]["sku"]["enum"]
    assert set(enum) == set(menu)
    assert add["strict"] is True


# --- tool execution drives the real A2A handoff ----------------------------- #
def test_run_tool_add_then_submit(ordering, kitchen, menu):
    http = TestClient(kitchen.app)
    card = {"_base_url": ""}  # TestClient posts to the kitchen app at "/"
    cart = {}

    ordering.run_tool("add_to_order", {"sku": "cheeseburger", "quantity": 2},
                       http, card, menu, cart)
    ordering.run_tool("add_to_order", {"sku": "fries", "quantity": 1},
                       http, card, menu, cart)
    assert cart == {"cheeseburger": 2, "fries": 1}

    result = ordering.run_tool("submit_order", {}, http, card, menu, cart)
    assert "confirmed" in result.lower()
    assert cart == {}  # cleared after a successful submit


def test_submit_empty_order_is_noop(ordering, kitchen, menu):
    http = TestClient(kitchen.app)
    result = ordering.run_tool("submit_order", {}, http, {"_base_url": ""},
                               menu, {})
    assert "empty" in result.lower()


# --- the Claude tool-use loop, with the SDK mocked -------------------------- #
@dataclass
class _Block:
    type: str
    text: str = ""
    name: str = ""
    id: str = ""
    input: dict = field(default_factory=dict)


@dataclass
class _Response:
    content: list
    stop_reason: str


def _install_fake_anthropic(scripted_responses):
    """Inject a fake `anthropic` module whose create() returns the scripted
    responses in order."""
    calls = {"n": 0}

    class FakeMessages:
        def create(self, **kwargs):
            resp = scripted_responses[calls["n"]]
            calls["n"] += 1
            return resp

    class FakeClient:
        def __init__(self, *a, **k):
            self.messages = FakeMessages()

    module = types.ModuleType("anthropic")
    module.Anthropic = FakeClient
    sys.modules["anthropic"] = module
    return calls


def test_llm_loop_adds_and_submits(ordering, kitchen, menu, monkeypatch, capsys):
    scripted = [
        _Response(
            content=[
                _Block("text", text="Two cheeseburgers and a shake, coming up."),
                _Block("tool_use", name="add_to_order", id="a",
                       input={"sku": "cheeseburger", "quantity": 2}),
                _Block("tool_use", name="add_to_order", id="b",
                       input={"sku": "milkshake", "quantity": 1}),
            ],
            stop_reason="tool_use",
        ),
        _Response(
            content=[_Block("tool_use", name="submit_order", id="c", input={})],
            stop_reason="tool_use",
        ),
        _Response(
            content=[_Block("text", text="All set — your order is in!")],
            stop_reason="end_turn",
        ),
    ]
    _install_fake_anthropic(scripted)
    lines = iter(["two cheeseburgers and a shake, that's it", "quit"])
    monkeypatch.setattr(ordering, "input", lambda *a: next(lines),
                        raising=False)

    http = TestClient(kitchen.app)
    ordering.run_llm_session(http, {"_base_url": ""}, menu)

    out = capsys.readouterr().out
    assert "Two cheeseburgers and a shake" in out
    assert "All set" in out
