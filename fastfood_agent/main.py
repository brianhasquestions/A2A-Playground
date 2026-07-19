"""Fast-food restaurant agent (the "kitchen").

This is the specialist that actually owns the menu and fulfils orders. It
plays the same role in the fast-food demo that the weather/currency agents
play in the concierge demo, but it shows two extra A2A ideas:

  * Its Agent Card advertises the full machine-readable ``menu`` so a client
    can discover *what it sells* at the same time it discovers *that it
    sells*. Agent Cards are extensible, so we hang the menu off a custom
    ``menu`` field alongside the standard skills.

  * Orders arrive as a structured A2A **DataPart** (``kind: "data"``), not
    just free text. The kitchen treats its own menu as the source of truth:
    it re-prices every line from the menu, ignores whatever price a client
    might have guessed, assigns an order number, and returns a confirmation.

Exposes:
  GET  /.well-known/agent-card.json   -> Agent Card (discovery, incl. menu)
  POST /                              -> JSON-RPC 2.0 endpoint, "message/send"
"""

import itertools
import sys
import time
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

AGENT_NAME = "fastfood-agent"
PORT = 9003

app = FastAPI(title=AGENT_NAME)

# The kitchen owns the menu. Keys are stable SKUs a client refers to; the
# name/price are what the kitchen charges regardless of what a client sends.
MENU = {
    "cheeseburger": {"name": "Cheeseburger", "price": 4.99},
    "hamburger": {"name": "Hamburger", "price": 3.99},
    "chicken_sandwich": {"name": "Chicken Sandwich", "price": 5.49},
    "veggie_wrap": {"name": "Veggie Wrap", "price": 5.29},
    "fries": {"name": "Fries", "price": 2.49},
    "onion_rings": {"name": "Onion Rings", "price": 2.99},
    "soda": {"name": "Soda", "price": 1.99},
    "milkshake": {"name": "Milkshake", "price": 3.49},
}

TAX_RATE = 0.08

# Sequential order numbers for the life of the process, starting at 1001.
_order_counter = itertools.count(1001)


def menu_for_card() -> list[dict[str, Any]]:
    """The menu in the shape we advertise on the Agent Card."""
    return [
        {"sku": sku, "name": item["name"], "price": item["price"]}
        for sku, item in MENU.items()
    ]


def build_agent_card() -> dict[str, Any]:
    return {
        "name": AGENT_NAME,
        "description": (
            "Takes fast-food orders and returns a priced confirmation. "
            "Advertises its full menu on this card."
        ),
        "url": f"http://127.0.0.1:{PORT}/",
        "version": "1.0.0",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["text", "data"],
        "defaultOutputModes": ["text", "data"],
        "skills": [
            {
                "id": "place_order",
                "name": "Place a food order",
                "description": (
                    "Accepts a structured order (a data part with a list of "
                    "{sku, qty} lines) and returns a priced confirmation "
                    "with an order number, subtotal, tax, and total."
                ),
                "tags": ["food", "order", "fast food", "restaurant"],
                "examples": ["Place an order for 2 cheeseburgers and fries"],
            },
            {
                "id": "get_menu",
                "name": "Get the menu",
                "description": (
                    "Send a text message containing 'menu' to receive the "
                    "menu as text. The same menu is on the Agent Card."
                ),
                "tags": ["menu", "food"],
                "examples": ["menu"],
            },
        ],
        # Custom extension: the machine-readable menu, discovered with the card.
        "menu": menu_for_card(),
    }


def render_menu_text() -> str:
    lines = ["Menu:"]
    for sku, item in MENU.items():
        lines.append(f"  {item['name']} (${item['price']:.2f})  [sku: {sku}]")
    return "\n".join(lines)


def price_order(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Re-price an order against the kitchen's own menu.

    Returns a receipt dict with accepted lines, any rejected lines, and the
    computed money fields. Prices sent by the client are ignored on purpose.
    """
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    subtotal = 0.0

    for line in items:
        sku = str(line.get("sku", "")).lower().strip()
        try:
            qty = int(line.get("qty", 1))
        except (TypeError, ValueError):
            qty = 0

        if sku not in MENU:
            rejected.append({"sku": sku, "reason": "not on menu"})
            continue
        if qty <= 0:
            rejected.append({"sku": sku, "reason": "quantity must be >= 1"})
            continue

        item = MENU[sku]
        line_total = round(item["price"] * qty, 2)
        subtotal += line_total
        accepted.append(
            {
                "sku": sku,
                "name": item["name"],
                "qty": qty,
                "unit_price": item["price"],
                "line_total": line_total,
            }
        )

    subtotal = round(subtotal, 2)
    tax = round(subtotal * TAX_RATE, 2)
    total = round(subtotal + tax, 2)
    return {
        "accepted": accepted,
        "rejected": rejected,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
    }


def confirmation_text(order_number: int, receipt: dict[str, Any]) -> str:
    if not receipt["accepted"]:
        detail = ", ".join(
            f"{r['sku']} ({r['reason']})" for r in receipt["rejected"]
        )
        return f"Order rejected — nothing valid to make. Issues: {detail}."

    lines = [f"Order #{order_number} confirmed. The kitchen is on it!"]
    for item in receipt["accepted"]:
        lines.append(
            f"  {item['qty']}x {item['name']} "
            f"@ ${item['unit_price']:.2f} = ${item['line_total']:.2f}"
        )
    lines.append(f"  Subtotal: ${receipt['subtotal']:.2f}")
    lines.append(f"  Tax:      ${receipt['tax']:.2f}")
    lines.append(f"  Total:    ${receipt['total']:.2f}")
    if receipt["rejected"]:
        skipped = ", ".join(r["sku"] for r in receipt["rejected"])
        lines.append(f"  (Skipped, not on menu: {skipped})")
    return "\n".join(lines)


def extract_text(message: dict[str, Any]) -> str:
    """Concatenate the text of every text part in an A2A message."""
    parts = message.get("parts", [])
    return " ".join(
        part.get("text", "")
        for part in parts
        if part.get("kind") == "text" or part.get("type") == "text"
    )


def extract_order_items(message: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull order line items out of the first data part that carries them."""
    for part in message.get("parts", []):
        if part.get("kind") == "data" or part.get("type") == "data":
            data = part.get("data", {})
            items = data.get("items")
            if isinstance(items, list):
                return items
    return []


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
    items = extract_order_items(message)
    text = extract_text(message)

    artifact_parts: list[dict[str, Any]]
    if items:
        order_number = next(_order_counter)
        receipt = price_order(items)
        receipt["order_number"] = order_number
        artifact_name = "order_confirmation"
        artifact_parts = [
            {"kind": "text", "text": confirmation_text(order_number, receipt)},
            {"kind": "data", "data": receipt},
        ]
    elif "menu" in text.lower():
        artifact_name = "menu"
        artifact_parts = [
            {"kind": "text", "text": render_menu_text()},
            {"kind": "data", "data": {"menu": menu_for_card()}},
        ]
    else:
        artifact_name = "help"
        artifact_parts = [
            {
                "kind": "text",
                "text": (
                    "Send 'menu' for the menu, or a data part with "
                    "{items: [{sku, qty}]} to place an order."
                ),
            }
        ]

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
                "name": artifact_name,
                "parts": artifact_parts,
            }
        ],
    }

    return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": task})


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=PORT)
