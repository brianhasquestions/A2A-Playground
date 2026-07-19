"""A2A auth example — an agent that requires a bearer token.

Its Agent Card advertises a bearer `securityScheme`, which is how an A2A client
*discovers* that it must authenticate. Calls without a valid token are rejected
with HTTP 401; calls carrying `Authorization: Bearer <token>` succeed.

Run it, then run client.py in another terminal:
    python examples/auth/premium_agent.py
    python examples/auth/client.py
"""

from a2a import server

# Wire config. The token is a DEMO secret — fine for a local example, but in a
# real system it would come from a secret store, never be committed, and be
# unique per client. client.py imports these so the two always agree.
PORT = 9101
URL = f"http://127.0.0.1:{PORT}"
TOKEN = "demo-token-9f3c1a"  # noqa: S105 (demo only, not a real secret)

SKILLS = [
    {
        "id": "market_tip",
        "name": "Premium market tip",
        "description": "Returns a subscribers-only market tip.",
        "tags": ["finance", "premium"],
    }
]


def handle_send(params: dict) -> dict:
    # Auth is already enforced by the app (require_auth), so if we're here the
    # caller presented a valid token.
    tip = "Diversify, hold for the long term, and ignore the daily noise."
    return server.make_task(
        [server.artifact("tip", [server.text_part(f"Premium tip: {tip}")])]
    )


CARD = server.agent_card(
    "premium-data-agent",
    "Subscriber-only market data. Requires a bearer token.",
    PORT,
    SKILLS,
    requires_auth=True,
)

app = server.create_app(
    CARD, {"message/send": handle_send}, require_auth=TOKEN
)


if __name__ == "__main__":
    server.run(app, PORT)
