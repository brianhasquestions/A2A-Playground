"""On-device rider agent — the app on your phone that hails the vehicle.

It discovers the local vehicle agent, authenticates with the rider token,
requests a ride, and follows the vehicle's live status to your door.

    python examples/taxi/vehicle_agent.py   # terminal 1  (the car)
    python examples/taxi/rider.py            # terminal 2  (your phone)
"""

from a2a import client

from vehicle_agent import RIDER_TOKEN, V_URL


def main() -> None:
    print("On-device rider agent: looking for a nearby vehicle...")
    card = client.discover(V_URL, token=RIDER_TOKEN)
    print(f"  found {card['name']!r} at {card['_base_url']} "
          f"(auth required: {'security' in card}).\n")

    task = client.send(
        V_URL,
        text="I need a ride",
        data={"pickup": "5th & Main", "dropoff": "Airport Terminal 2"},
        token=RIDER_TOKEN,
    )
    print(f"Ride requested (task {task['id']}). Tracking your vehicle:\n")

    def show(snapshot: dict) -> None:
        print(f"  \N{AUTOMOBILE} {client.status_note(snapshot)}")

    final = client.poll_until_done(
        V_URL, task["id"], token=RIDER_TOKEN, on_update=show
    )
    print(f"\n{client.task_text(final)}")


if __name__ == "__main__":
    main()
