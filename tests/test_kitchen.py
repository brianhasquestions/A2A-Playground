"""Fast-food kitchen: menu on the card, authoritative pricing, DataPart order."""

import uuid

from fastapi.testclient import TestClient


def test_card_advertises_machine_readable_menu(kitchen):
    card = TestClient(kitchen.app).get(
        "/.well-known/agent-card.json"
    ).json()
    assert card["name"] == "fastfood-agent"
    skus = {item["sku"] for item in card["menu"]}
    assert "cheeseburger" in skus
    assert any(s["id"] == "place_order" for s in card["skills"])


def test_pricing_is_authoritative(kitchen):
    # Client sends a bogus price and an off-menu item; the kitchen ignores
    # the price (charges its own) and rejects the unknown SKU.
    receipt = kitchen.price_order(
        [
            {"sku": "cheeseburger", "qty": 2, "price": 0.01},
            {"sku": "caviar", "qty": 1},
        ]
    )
    accepted = {a["sku"]: a for a in receipt["accepted"]}
    assert accepted["cheeseburger"]["unit_price"] == 4.99
    assert receipt["subtotal"] == 9.98
    assert any(r["sku"] == "caviar" for r in receipt["rejected"])


def test_tax_and_total(kitchen):
    receipt = kitchen.price_order([{"sku": "fries", "qty": 1}])
    assert receipt["subtotal"] == 2.49
    assert receipt["tax"] == round(2.49 * kitchen.TAX_RATE, 2)
    assert receipt["total"] == round(receipt["subtotal"] + receipt["tax"], 2)


def test_bad_quantity_is_rejected(kitchen):
    receipt = kitchen.price_order([{"sku": "fries", "qty": 0}])
    assert receipt["accepted"] == []
    assert receipt["rejected"][0]["sku"] == "fries"


def test_order_via_datapart_returns_confirmation(kitchen):
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": str(uuid.uuid4()),
                "parts": [
                    {"kind": "text", "text": "order please"},
                    {
                        "kind": "data",
                        "data": {"items": [{"sku": "milkshake", "qty": 2}]},
                    },
                ],
            }
        },
    }
    body = TestClient(kitchen.app).post("/", json=payload).json()
    task = body["result"]
    text = task["artifacts"][0]["parts"][0]["text"]
    assert "confirmed" in text.lower()
    # The receipt also comes back as a structured data part.
    data_parts = [
        p for p in task["artifacts"][0]["parts"] if p.get("kind") == "data"
    ]
    assert data_parts and data_parts[0]["data"]["total"] == round(
        2 * 3.49 * (1 + kitchen.TAX_RATE), 2
    )


def test_menu_query_returns_menu(kitchen):
    payload = {
        "jsonrpc": "2.0",
        "id": "1",
        "method": "message/send",
        "params": {
            "message": {
                "role": "user",
                "messageId": "m",
                "parts": [{"kind": "text", "text": "can I see the menu?"}],
            }
        },
    }
    body = TestClient(kitchen.app).post("/", json=payload).json()
    assert body["result"]["artifacts"][0]["name"] == "menu"
