"""Long-running task example — an agent whose work takes a while.

`message/send` returns a Task immediately with state `working` and an id. The
task then advances through states over time (queued -> gathering -> analyzing
-> completed). The client polls `tasks/get` to follow progress — this is how
an A2A client tracks a long job without holding a connection open.

    python examples/long_running/report_agent.py   # terminal 1
    python examples/long_running/client.py          # terminal 2

The per-stage delay is A2A_DEMO_STEP seconds (default 1.0); tests set it small.
"""

import os

from a2a import server

PORT = 9120
URL = f"http://127.0.0.1:{PORT}"
STEP = float(os.environ.get("A2A_DEMO_STEP", "1.0"))

STORE = server.TaskStore()


def handle_send(params: dict) -> dict:
    topic = server.extract_text(params.get("message", {})) or "your report"
    plan = [
        {"after": 0.0, "state": "working",
         "note": "Request received; queued for processing."},
        {"after": 1 * STEP, "state": "working",
         "note": "Gathering source data..."},
        {"after": 2 * STEP, "state": "working",
         "note": "Analyzing and drafting..."},
        {"after": 3 * STEP, "state": "completed",
         "note": "Report ready.",
         "artifacts": [server.artifact("report", [server.text_part(
             f"Report on '{topic}': 12 pages, 3 charts, conclusions attached."
         )])]},
    ]
    return STORE.start(plan).snapshot()


def handle_get(params: dict) -> dict:
    return STORE.snapshot(params.get("id"))


CARD = server.agent_card(
    "report-agent",
    "Generates a report as a long-running task; poll tasks/get for progress.",
    PORT,
    [{
        "id": "generate_report",
        "name": "Generate a report",
        "description": "Starts a long-running report job and returns a task "
                       "to poll.",
        "tags": ["report", "async", "long-running"],
    }],
    streaming=True,
)

app = server.create_app(
    CARD, {"message/send": handle_send, "tasks/get": handle_get}
)


if __name__ == "__main__":
    server.run(app, PORT)
