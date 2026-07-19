"""Client-side A2A helpers shared by the example agents/clients.

Synchronous (httpx.Client) because the examples are simple scripts. Every call
accepts an optional ``token`` (sent as ``Authorization: Bearer``) and an
optional ``http`` client — passing an in-process client lets tests exercise
these helpers against an app without opening a socket.
"""

import time
import uuid
from typing import Any, Callable, Optional

import httpx


class A2AClientError(Exception):
    """Raised when an A2A call returns a transport or JSON-RPC error."""


def _headers(token: Optional[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def discover(
    base_url: str,
    *,
    token: Optional[str] = None,
    http: Optional[httpx.Client] = None,
) -> dict[str, Any]:
    """Fetch an agent's Agent Card and tag it with its base URL."""
    client = http or httpx.Client(timeout=30.0)
    try:
        resp = client.get(
            f"{base_url}/.well-known/agent-card.json", headers=_headers(token)
        )
        resp.raise_for_status()
        card = resp.json()
        card["_base_url"] = base_url
        return card
    finally:
        if http is None:
            client.close()


def rpc(
    base_url: str,
    method: str,
    params: dict[str, Any],
    *,
    token: Optional[str] = None,
    http: Optional[httpx.Client] = None,
) -> dict[str, Any]:
    """Make one JSON-RPC call and return the ``result`` (raising on error)."""
    payload = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": method,
        "params": params,
    }
    client = http or httpx.Client(timeout=30.0)
    try:
        resp = client.post(base_url + "/", json=payload,
                           headers=_headers(token))
    finally:
        if http is None:
            client.close()

    if resp.status_code == 401:
        raise A2AClientError("Unauthorized (401): a valid bearer token "
                             "is required by this agent.")
    resp.raise_for_status()
    body = resp.json()
    if "error" in body:
        raise A2AClientError(
            f"{method} failed: {body['error']['message']} "
            f"(code {body['error']['code']})"
        )
    return body["result"]


def build_message(
    text: Optional[str] = None, data: Optional[dict[str, Any]] = None
) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if text is not None:
        parts.append({"kind": "text", "text": text})
    if data is not None:
        parts.append({"kind": "data", "data": data})
    return {"role": "user", "messageId": str(uuid.uuid4()), "parts": parts}


def send(
    base_url: str,
    *,
    text: Optional[str] = None,
    data: Optional[dict[str, Any]] = None,
    token: Optional[str] = None,
    http: Optional[httpx.Client] = None,
) -> dict[str, Any]:
    """Send a ``message/send`` and return the resulting Task."""
    return rpc(
        base_url,
        "message/send",
        {"message": build_message(text, data)},
        token=token,
        http=http,
    )


def get_task(
    base_url: str,
    task_id: str,
    *,
    token: Optional[str] = None,
    http: Optional[httpx.Client] = None,
) -> dict[str, Any]:
    """Fetch the current state of a task via ``tasks/get``."""
    return rpc(base_url, "tasks/get", {"id": task_id}, token=token, http=http)


TERMINAL_STATES = {"completed", "failed", "canceled", "rejected"}


def poll_until_done(
    base_url: str,
    task_id: str,
    *,
    token: Optional[str] = None,
    http: Optional[httpx.Client] = None,
    interval: float = 0.25,
    timeout: float = 30.0,
    on_update: Optional[Callable[[dict[str, Any]], None]] = None,
) -> dict[str, Any]:
    """Poll ``tasks/get`` until the task reaches a terminal state.

    ``on_update`` is called with each task snapshot whose status message
    changed, so a caller can print live progress.
    """
    deadline = time.time() + timeout
    last_note = None
    while True:
        task = get_task(base_url, task_id, token=token, http=http)
        note = task.get("status", {}).get("message")
        if on_update is not None and note != last_note:
            on_update(task)
            last_note = note
        if task.get("status", {}).get("state") in TERMINAL_STATES:
            return task
        if time.time() > deadline:
            raise A2AClientError(f"Task {task_id} did not finish in "
                                 f"{timeout}s (last state: "
                                 f"{task.get('status', {}).get('state')}).")
        time.sleep(interval)


# --------------------------------------------------------------------------- #
# Reading tasks
# --------------------------------------------------------------------------- #
def task_text(task: dict[str, Any]) -> str:
    return "\n".join(
        part["text"]
        for art in task.get("artifacts", [])
        for part in art.get("parts", [])
        if "text" in part
    )


def task_data(task: dict[str, Any]) -> dict[str, Any]:
    for art in task.get("artifacts", []):
        for part in art.get("parts", []):
            if part.get("kind") == "data":
                return part.get("data", {})
    return {}


def status_note(task: dict[str, Any]) -> str:
    message = task.get("status", {}).get("message") or {}
    return " ".join(
        p.get("text", "") for p in message.get("parts", []) if "text" in p
    )
