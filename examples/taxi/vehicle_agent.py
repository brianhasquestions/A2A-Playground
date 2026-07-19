"""Taxi example — a vehicle agent you can hail from an on-device agent.

This is the "local agents" scenario: an agent running on your phone (rider.py)
discovers a nearby vehicle agent and requests a ride. It combines three ideas
from the earlier examples in one realistic flow:

  * auth        — the vehicle only accepts rides from a rider with a token
  * long-running — a ride progresses over time (requested -> driver assigned
                   -> en route -> arrived); the rider polls to follow it
  * discovery   — the rider learns the vehicle's capabilities from its card

    python examples/taxi/vehicle_agent.py   # terminal 1  (the car)
    python examples/taxi/rider.py            # terminal 2  (your phone)

The per-stage delay is A2A_DEMO_STEP seconds (default 1.0); tests set it small.
"""

import itertools
import os

from a2a import server

V_PORT = 9131
V_URL = f"http://127.0.0.1:{V_PORT}"
# The rider authenticates to the vehicle with this token (demo only).
RIDER_TOKEN = "demo-rider-4d81c0"  # noqa: S105 (demo only, not a real secret)
STEP = float(os.environ.get("A2A_DEMO_STEP", "1.0"))

STORE = server.TaskStore()
_ride_ids = itertools.count(1)


def handle_send(params: dict) -> dict:
    data = server.extract_data(params.get("message", {}))
    pickup = data.get("pickup", "your location")
    dropoff = data.get("dropoff", "your destination")
    ride_id = f"RIDE-{next(_ride_ids):04d}"

    plan = [
        {"after": 0.0, "state": "working",
         "note": f"{ride_id}: request received; finding a nearby vehicle..."},
        {"after": 1 * STEP, "state": "working",
         "note": "Driver assigned: Alex in a blue sedan, 3 min away."},
        {"after": 2 * STEP, "state": "working",
         "note": f"En route to pick you up at {pickup}."},
        {"after": 3 * STEP, "state": "completed",
         "note": "Arrived at pickup.",
         "artifacts": [server.artifact("ride", [
             server.text_part(
                 f"{ride_id}: your vehicle has arrived at {pickup}. "
                 f"Heading to {dropoff}."),
             server.data_part({
                 "ride_id": ride_id, "driver": "Alex",
                 "vehicle": "blue sedan", "pickup": pickup,
                 "dropoff": dropoff, "status": "arrived",
             }),
         ])]},
    ]
    return STORE.start(plan).snapshot()


def handle_get(params: dict) -> dict:
    return STORE.snapshot(params.get("id"))


CARD = server.agent_card(
    "vehicle-agent",
    "An autonomous vehicle you can hail. Requires the rider's token.",
    V_PORT,
    [{
        "id": "request_ride",
        "name": "Request a ride",
        "description": "Request a ride with a data part {pickup, dropoff}; "
                       "poll tasks/get to follow the vehicle to you.",
        "tags": ["taxi", "ride", "transport", "local"],
    }],
    streaming=True,
    requires_auth=True,
)

app = server.create_app(
    CARD,
    {"message/send": handle_send, "tasks/get": handle_get},
    require_auth=RIDER_TOKEN,
)


if __name__ == "__main__":
    server.run(app, V_PORT)
