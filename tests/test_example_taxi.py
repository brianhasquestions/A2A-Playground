"""Integration test: taxi — auth + long-running ride tracked to completion."""

import pytest

from a2a import client


def test_ride_requires_auth_and_completes(serve, vehicle):
    with serve(vehicle.app, vehicle.V_PORT):
        # Discovery is public; it tells the rider a token is needed.
        card = client.discover(vehicle.V_URL)
        assert "security" in card

        # Hailing without the rider token is rejected.
        with pytest.raises(client.A2AClientError):
            client.send(vehicle.V_URL,
                        data={"pickup": "a", "dropoff": "b"})

        # With the token, the ride is dispatched and tracked to arrival.
        task = client.send(
            vehicle.V_URL, text="ride",
            data={"pickup": "5th & Main", "dropoff": "Airport"},
            token=vehicle.RIDER_TOKEN,
        )
        final = client.poll_until_done(
            vehicle.V_URL, task["id"], token=vehicle.RIDER_TOKEN,
            interval=0.02, timeout=15,
        )
        ride = client.task_data(final)
        assert ride["status"] == "arrived"
        assert ride["pickup"] == "5th & Main"
        assert ride["driver"] == "Alex"
