"""Ordering agent (the customer-facing "cashier"), powered by Claude.

A person talks to this agent in plain English and builds up an order over
several turns. The agent **remembers** the order in memory (the ``cart``) and
sends nothing to the kitchen until the customer is ready -- at which point it
hands the whole accumulated order to the separate fast-food agent over A2A and
relays the confirmation back. This is the "one agent takes the order and
remembers it, then later passes it to the fast-food agent" flow.

What makes this the *real* (non-hollow) version of the demo:

  * The brain is a **Claude tool-use loop**. Claude reads the discovered menu,
    understands free-form requests ("gimme a couple cheeseburgers and a
    shake"), and calls tools to mutate the cart and submit the order. The
    Python code owns the cart and the A2A handoff; Claude owns the language
    and the decisions.

  * If no ``ANTHROPIC_API_KEY`` is set, it automatically falls back to a
    deterministic command parser (``add``/``remove``/``send``/...) so the demo
    still runs fully offline. Set the key to get the conversational version.

Two A2A ideas still show up regardless of which brain is driving:

  * **Discovery** -- on startup it reads the fast-food agent's Agent Card and
    learns the menu from it, instead of hardcoding what's for sale.

  * **Structured handoff** -- the order is sent as an A2A *data part*
    (``kind: "data"``) carrying ``{items: [{sku, qty}]}``; the kitchen
    re-prices authoritatively from its own menu.

Run the kitchen first, then run this interactively:
    python fastfood_agent/main.py      # terminal 1
    python ordering_agent/main.py      # terminal 2

Environment:
    ANTHROPIC_API_KEY   enables the Claude-powered conversational mode.
    A2A_MODEL           model id to use (default: claude-opus-4-8).
"""

import sys
import uuid
from typing import Any, Optional

import httpx

from a2a.config import get_api_key, get_model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FASTFOOD_URL = "http://127.0.0.1:9003"
MODEL = get_model()


# --------------------------------------------------------------------------- #
# A2A: discovery + structured order handoff (shared by both brains)
# --------------------------------------------------------------------------- #
def discover(client: httpx.Client, base_url: str) -> dict[str, Any]:
    resp = client.get(f"{base_url}/.well-known/agent-card.json")
    resp.raise_for_status()
    card = resp.json()
    card["_base_url"] = base_url
    return card


def build_menu_index(card: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Map every SKU from the discovered card's menu to its menu entry."""
    return {entry["sku"]: entry for entry in card.get("menu", [])}


def submit_order(
    client: httpx.Client, card: dict[str, Any], cart: dict[str, int]
) -> str:
    """Hand the accumulated cart to the fast-food agent over A2A."""
    items = [{"sku": sku, "qty": qty} for sku, qty in cart.items()]
    summary = ", ".join(f"{qty}x {sku}" for sku, qty in cart.items())
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": str(uuid.uuid4()),
                "parts": [
                    {"kind": "text", "text": f"Placing order: {summary}"},
                    {"kind": "data", "data": {"items": items}},
                ],
            }
        },
    }
    resp = client.post(card["_base_url"] + "/", json=payload)
    resp.raise_for_status()
    body = resp.json()

    if "error" in body:
        return f"[kitchen error: {body['error']['message']}]"

    task = body["result"]
    texts = []
    for artifact in task.get("artifacts", []):
        for part in artifact.get("parts", []):
            if "text" in part:
                texts.append(part["text"])
    return "\n".join(texts) if texts else "[no confirmation text]"


def cart_summary(cart: dict[str, int], menu: dict[str, dict[str, Any]]) -> str:
    if not cart:
        return "The order is currently empty."
    lines = []
    running = 0.0
    for sku, qty in cart.items():
        entry = menu[sku]
        line_total = entry["price"] * qty
        running += line_total
        lines.append(f"{qty}x {entry['name']} (${line_total:.2f})")
    return (
        ", ".join(lines)
        + f". Estimated subtotal ${running:.2f} (kitchen confirms on send)."
    )


# --------------------------------------------------------------------------- #
# Claude-powered brain: a tool-use loop over the cart + A2A submit
# --------------------------------------------------------------------------- #
def build_tools(menu: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Define the tools Claude uses to manage the order.

    ``sku`` is a strict enum of the discovered menu, so Claude can never
    invent an item that isn't for sale.
    """
    skus = list(menu.keys())
    return [
        {
            "name": "add_to_order",
            "description": (
                "Add a menu item to the customer's current order. Call once "
                "per distinct item; use quantity for multiples."
            ),
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "sku": {"type": "string", "enum": skus},
                    "quantity": {"type": "integer", "minimum": 1},
                },
                "required": ["sku", "quantity"],
                "additionalProperties": False,
            },
        },
        {
            "name": "remove_from_order",
            "description": "Remove a menu item from the current order.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {"sku": {"type": "string", "enum": skus}},
                "required": ["sku"],
                "additionalProperties": False,
            },
        },
        {
            "name": "view_order",
            "description": (
                "Read back the current order and its estimated subtotal. The "
                "order is only remembered locally until submit_order is called."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "submit_order",
            "description": (
                "Send the whole accumulated order to the fast-food kitchen "
                "over A2A and get back a priced confirmation with an order "
                "number. Only call this once the customer confirms they're "
                "done ordering."
            ),
            "input_schema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    ]


def run_tool(
    name: str,
    tool_input: dict[str, Any],
    http: httpx.Client,
    card: dict[str, Any],
    menu: dict[str, dict[str, Any]],
    cart: dict[str, int],
) -> str:
    """Execute one tool call and return a text result for Claude."""
    if name == "add_to_order":
        sku = tool_input["sku"]
        qty = int(tool_input.get("quantity", 1))
        cart[sku] = cart.get(sku, 0) + qty
        return f"Added {qty}x {menu[sku]['name']}. {cart_summary(cart, menu)}"
    if name == "remove_from_order":
        sku = tool_input["sku"]
        if sku not in cart:
            return f"{menu[sku]['name']} isn't in the order. No change."
        del cart[sku]
        return f"Removed {menu[sku]['name']}. {cart_summary(cart, menu)}"
    if name == "view_order":
        return cart_summary(cart, menu)
    if name == "submit_order":
        if not cart:
            return "The order is empty; nothing to submit."
        confirmation = submit_order(http, card, cart)
        cart.clear()
        return f"KITCHEN CONFIRMATION:\n{confirmation}"
    return f"Unknown tool: {name}"


def build_system_prompt(menu: dict[str, dict[str, Any]]) -> str:
    lines = [
        f"  - {entry['name']} (${entry['price']:.2f}) [sku: {sku}]"
        for sku, entry in menu.items()
    ]
    menu_text = "\n".join(lines)
    return (
        "You are a friendly, efficient cashier taking a fast-food order by "
        "chat. Keep replies short and natural.\n\n"
        "The menu (the only things you can sell) is:\n"
        f"{menu_text}\n\n"
        "Use the tools to manage the order. The order is remembered as the "
        "customer adds to it; nothing reaches the kitchen until you call "
        "submit_order. Confirm items back to the customer as you add them. "
        "If a request isn't on the menu, say so and suggest the closest "
        "option. When the customer says they're done (e.g. 'that's it', "
        "'place it', 'send it'), call submit_order and then relay the "
        "kitchen's confirmation, including the order number and total."
    )


def run_llm_session(
    http: httpx.Client, card: dict[str, Any], menu: dict[str, dict[str, Any]]
) -> None:
    import anthropic

    client = anthropic.Anthropic(api_key=get_api_key())
    tools = build_tools(menu)
    system = build_system_prompt(menu)
    cart: dict[str, int] = {}
    messages: list[dict[str, Any]] = []

    print(
        f"Claude-powered cashier ready (model: {MODEL}). Just talk to me — "
        "e.g. 'can I get two cheeseburgers and a shake?'\n(type 'quit' to "
        "exit)\n"
    )

    while True:
        line = input("You: ")
        if line.strip().lower() in {"quit", "exit"}:
            break
        if not line.strip():
            continue

        messages.append({"role": "user", "content": line})

        # Agentic loop: let Claude call tools until it's done for this turn.
        while True:
            response = client.messages.create(
                model=MODEL,
                max_tokens=1024,
                system=system,
                tools=tools,
                messages=messages,
            )
            messages.append({"role": "assistant", "content": response.content})

            for block in response.content:
                if block.type == "text" and block.text.strip():
                    print(f"Cashier: {block.text.strip()}")

            if response.stop_reason != "tool_use":
                break

            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    result = run_tool(
                        block.name, block.input, http, card, menu, cart
                    )
                    tool_results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": result,
                        }
                    )
            messages.append({"role": "user", "content": tool_results})


# --------------------------------------------------------------------------- #
# Deterministic fallback brain (no API key): a simple command parser
# --------------------------------------------------------------------------- #
def resolve_sku(text: str, menu: dict[str, dict[str, Any]]) -> Optional[str]:
    """Best-effort match of free text to a menu SKU."""
    query = text.strip().lower()
    if not query:
        return None
    underscored = query.replace(" ", "_")
    if underscored in menu:
        return underscored
    for sku, entry in menu.items():
        if query == entry["name"].lower():
            return sku
    for sku, entry in menu.items():
        if query in entry["name"].lower() or query in sku.replace("_", " "):
            return sku
    return None


def parse_add(args: str) -> tuple[int, str]:
    tokens = args.split()
    if tokens and tokens[0].isdigit():
        return max(int(tokens[0]), 1), " ".join(tokens[1:])
    return 1, args.strip()


def run_manual_session(
    http: httpx.Client, card: dict[str, Any], menu: dict[str, dict[str, Any]]
) -> None:
    cart: dict[str, int] = {}
    print(
        "No ANTHROPIC_API_KEY set — running the deterministic command mode.\n"
        "Commands: menu | add [qty] <item> | remove <item> | cart | clear | "
        "send | quit\n"
    )

    while True:
        line = input("You: ")
        stripped = line.strip()
        if stripped.lower() in {"quit", "exit"}:
            break
        if not stripped:
            continue

        parts = stripped.split(maxsplit=1)
        command = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        if command == "menu":
            for sku, entry in menu.items():
                print(f"  {entry['name']:<18} ${entry['price']:.2f}  [{sku}]")
        elif command == "add":
            qty, item = parse_add(args)
            sku = resolve_sku(item, menu)
            if sku is None:
                print(f"  '{item}' isn't on the menu. Type 'menu'.")
            else:
                cart[sku] = cart.get(sku, 0) + qty
                print(f"  Added {qty}x {menu[sku]['name']}. (remembered)")
        elif command == "remove":
            sku = resolve_sku(args, menu)
            if sku is None or sku not in cart:
                print(f"  '{args.strip()}' isn't in your order.")
            else:
                del cart[sku]
                print(f"  Removed {menu[sku]['name']}.")
        elif command in {"cart", "order"}:
            print(f"  {cart_summary(cart, menu)}")
        elif command == "clear":
            cart.clear()
            print("  Order cleared.")
        elif command in {"send", "submit"}:
            if not cart:
                print("  Your order is empty — add something first.")
            else:
                print("Sending order to the fast-food agent...")
                print(f"\n[fastfood-agent]\n{submit_order(http, card, cart)}\n")
                cart.clear()
        else:
            print(f"  Unknown command '{command}'.")


# --------------------------------------------------------------------------- #
def main() -> None:
    with httpx.Client(timeout=30.0) as http:
        print("Discovering the fast-food agent...")
        card = discover(http, FASTFOOD_URL)
        menu = build_menu_index(card)
        print(
            f"  found {card['name']!r} at {card['_base_url']} "
            f"— {len(menu)} menu items.\n"
        )

        if get_api_key():
            run_llm_session(http, card, menu)
        else:
            run_manual_session(http, card, menu)


if __name__ == "__main__":
    main()
