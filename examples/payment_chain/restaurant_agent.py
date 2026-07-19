"""Restaurant agent — the middle hop, both a server and a client.

It receives an order from the diner (server role), prices it from its own
menu, then calls the **payment agent over A2A** (client role) to authorize the
charge, and returns a paid confirmation. That's the multi-hop chain:

    diner  ->  restaurant  ->  payment

    python examples/payment_chain/payment_agent.py      # terminal 1
    python examples/payment_chain/restaurant_agent.py   # terminal 2
    python examples/payment_chain/diner.py              # terminal 3
"""

import itertools

from a2a import client, server

# The payment agent's URL + token are its own to publish; import them so the
# restaurant always talks to the right endpoint with the right credential.
from payment_agent import PAYMENT_TOKEN, P_URL

R_PORT = 9110
R_URL = f"http://127.0.0.1:{R_PORT}"
TAX_RATE = 0.08
MENU = {
    "burger": {"name": "Burger", "price": 6.49},
    "fries": {"name": "Fries", "price": 2.49},
    "soda": {"name": "Soda", "price": 1.99},
}

_order_ids = itertools.count(1)


def handle_send(params: dict) -> dict:
    items = server.extract_data(params.get("message", {})).get("items", [])
    accepted = []
    subtotal = 0.0
    for line in items:
        sku = str(line.get("sku", "")).lower()
        qty = int(line.get("qty", 1)) if str(line.get("qty", 1)).isdigit() \
            else 1
        if sku in MENU and qty > 0:
            line_total = round(MENU[sku]["price"] * qty, 2)
            subtotal += line_total
            accepted.append({"sku": sku, "name": MENU[sku]["name"],
                             "qty": qty, "line_total": line_total})

    if not accepted:
        return server.make_task(
            [server.artifact("order", [
                server.text_part("Nothing on the menu to order.")])],
            state="failed",
        )

    subtotal = round(subtotal, 2)
    tax = round(subtotal * TAX_RATE, 2)
    total = round(subtotal + tax, 2)
    order_id = f"ORD-{next(_order_ids):04d}"

    # --- the second hop: charge the card via the payment agent over A2A ---
    pay_task = client.send(
        P_URL,
        data={"amount": total, "order_id": order_id},
        token=PAYMENT_TOKEN,
    )
    payment = client.task_data(pay_task)

    lines = [f"Order {order_id} confirmed and paid:"]
    for item in accepted:
        lines.append(f"  {item['qty']}x {item['name']} "
                     f"= ${item['line_total']:.2f}")
    lines.append(f"  Subtotal ${subtotal:.2f} + tax ${tax:.2f} "
                 f"= ${total:.2f}")
    lines.append(f"  Payment {payment.get('auth_code')} "
                 f"({'approved' if payment.get('approved') else 'declined'})")

    receipt = {"order_id": order_id, "total": total, "payment": payment}
    return server.make_task([server.artifact("order_confirmation", [
        server.text_part("\n".join(lines)),
        server.data_part(receipt),
    ])])


CARD = server.agent_card(
    "restaurant-agent",
    "Takes a food order, prices it, and charges it via the payment agent.",
    R_PORT,
    [{
        "id": "place_order",
        "name": "Place and pay for an order",
        "description": "Accepts a data order {items:[{sku,qty}]} and returns "
                       "a paid confirmation.",
        "tags": ["food", "order", "payment"],
    }],
    extra={"menu": [{"sku": sku, **item} for sku, item in MENU.items()]},
)

app = server.create_app(CARD, {"message/send": handle_send})


if __name__ == "__main__":
    server.run(app, R_PORT)
