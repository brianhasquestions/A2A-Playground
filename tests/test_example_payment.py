"""Integration test: the multi-hop chain diner -> restaurant -> payment."""

import pytest

from a2a import client


def test_multihop_order_is_priced_and_paid(serve, payment, restaurant):
    with serve(payment.app, payment.P_PORT), \
            serve(restaurant.app, restaurant.R_PORT):
        # The diner only talks to the restaurant; the restaurant does the
        # second hop to the payment agent.
        task = client.send(
            restaurant.R_URL,
            data={"items": [{"sku": "burger", "qty": 2},
                            {"sku": "fries", "qty": 1}]},
        )
        receipt = client.task_data(task)
        # 2*6.49 + 2.49 = 15.47 subtotal, +8% tax = 16.71
        assert receipt["total"] == 16.71
        assert receipt["payment"]["approved"] is True
        assert receipt["payment"]["auth_code"].startswith("AUTH-")
        assert "confirmed and paid" in client.task_text(task)

        # The payment agent itself requires auth: a direct tokenless call fails.
        with pytest.raises(client.A2AClientError):
            client.send(payment.P_URL,
                        data={"amount": 10.0, "order_id": "x"})

        # ...and succeeds with the shared token.
        paid = client.send(payment.P_URL,
                           data={"amount": 10.0, "order_id": "x"},
                           token=payment.PAYMENT_TOKEN)
        assert client.task_data(paid)["approved"] is True
