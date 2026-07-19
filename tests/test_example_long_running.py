"""Integration test: long-running task progresses and completes via polling."""

from a2a import client


def test_task_progresses_to_completed(serve, report):
    with serve(report.app, report.PORT):
        task = client.send(report.URL, text="sales")
        assert task["status"]["state"] == "working"

        seen_states = []
        final = client.poll_until_done(
            report.URL, task["id"], interval=0.02, timeout=15,
            on_update=lambda s: seen_states.append(s["status"]["state"]),
        )
        assert final["status"]["state"] == "completed"
        assert "Report on 'sales'" in client.task_text(final)
        # It was genuinely long-running: we observed a working state first.
        assert "working" in seen_states
