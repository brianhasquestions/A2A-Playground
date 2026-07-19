"""Client for the long-running example: start a job, then poll it to completion.

    python examples/long_running/report_agent.py   # terminal 1
    python examples/long_running/client.py          # terminal 2
"""

from a2a import client

from report_agent import URL


def main() -> None:
    task = client.send(URL, text="Q3 sales performance")
    print(f"Started task {task['id']} — state: {task['status']['state']}")
    print("Polling for progress...\n")

    def show(snapshot: dict) -> None:
        state = snapshot["status"]["state"]
        print(f"  [{state}] {client.status_note(snapshot)}")

    final = client.poll_until_done(URL, task["id"], on_update=show)
    print(f"\nDone. Result: {client.task_text(final)}")


if __name__ == "__main__":
    main()
