"""Diner — the client that kicks off the chain.

Sends an order to the restaurant agent and prints the paid confirmation. The
diner never talks to the payment agent directly; the restaurant does that hop.

    python examples/payment_chain/diner.py
"""

from a2a import client

from restaurant_agent import R_URL


def main() -> None:
    order = {"items": [
        {"sku": "burger", "qty": 2},
        {"sku": "fries", "qty": 1},
        {"sku": "soda", "qty": 2},
    ]}
    print("Ordering: 2 burgers, 1 fries, 2 sodas...\n")
    task = client.send(R_URL, text="I'd like to order", data=order)
    print(client.task_text(task))


if __name__ == "__main__":
    main()
