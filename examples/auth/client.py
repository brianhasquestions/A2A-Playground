"""Client for the auth example: rejected without a token, succeeds with one.

    python examples/auth/premium_agent.py   # terminal 1
    python examples/auth/client.py          # terminal 2
"""

from a2a import client

# Import the endpoint + token from the agent module so they can't drift.
from premium_agent import TOKEN, URL


def main() -> None:
    card = client.discover(URL)
    print(f"Discovered {card['name']!r}.")
    print(f"  Security schemes advertised: {card.get('securitySchemes')}")

    # 1) No token — should be rejected.
    print("\nCalling WITHOUT a token...")
    try:
        client.send(URL, text="give me a tip")
        print("  Unexpected: the call succeeded without a token.")
    except client.A2AClientError as exc:
        print(f"  Rejected as expected: {exc}")

    # 2) With the token — should succeed.
    print("\nCalling WITH a valid token...")
    task = client.send(URL, text="give me a tip", token=TOKEN)
    print(f"  {client.task_text(task)}")


if __name__ == "__main__":
    main()
