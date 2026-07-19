"""Payment agent — the last hop in the chain.

Authorizes a charge for an amount and returns an auth code. It requires a
bearer token, so only trusted callers (the restaurant agent) can charge cards.

    python examples/payment_chain/payment_agent.py
"""

import itertools

from a2a import server

P_PORT = 9111
P_URL = f"http://127.0.0.1:{P_PORT}"
# The restaurant authenticates to the payment agent with this token.
PAYMENT_TOKEN = "demo-pay-7b2e55"  # noqa: S105 (demo only, not a real secret)

_auth_codes = itertools.count(50000)

SKILLS = [
    {
        "id": "authorize_payment",
        "name": "Authorize a payment",
        "description": "Authorize a charge for an amount; returns an auth "
                       "code. Expects a data part {amount, order_id}.",
        "tags": ["payment", "finance"],
    }
]


def handle_send(params: dict) -> dict:
    data = server.extract_data(params.get("message", {}))
    try:
        amount = round(float(data.get("amount", 0)), 2)
    except (TypeError, ValueError):
        amount = 0.0
    order_id = data.get("order_id", "unknown")

    if amount <= 0:
        return server.make_task(
            [server.artifact("payment", [
                server.text_part("Payment declined: invalid amount."),
                server.data_part({"approved": False, "order_id": order_id}),
            ])],
            state="failed",
        )

    code = f"AUTH-{next(_auth_codes)}"
    receipt = {
        "approved": True,
        "auth_code": code,
        "amount": amount,
        "order_id": order_id,
    }
    return server.make_task([server.artifact("payment_authorization", [
        server.text_part(f"Approved ${amount:.2f} — {code}."),
        server.data_part(receipt),
    ])])


CARD = server.agent_card(
    "payment-agent",
    "Authorizes card payments. Requires a bearer token.",
    P_PORT,
    SKILLS,
    requires_auth=True,
)

app = server.create_app(
    CARD, {"message/send": handle_send}, require_auth=PAYMENT_TOKEN
)


if __name__ == "__main__":
    server.run(app, P_PORT)
