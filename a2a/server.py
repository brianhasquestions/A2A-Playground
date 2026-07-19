"""Server-side A2A helpers shared by the example agents.

Keeps each example short: an Agent Card builder, Task/Part constructors, a
JSON-RPC ``message/send`` app factory with optional bearer-token auth, and a
small time-based task store for long-running tasks (``tasks/get`` polling).
"""

import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Parts, tasks, cards
# --------------------------------------------------------------------------- #
def text_part(text: str) -> dict[str, Any]:
    return {"kind": "text", "text": text}


def data_part(data: dict[str, Any]) -> dict[str, Any]:
    return {"kind": "data", "data": data}


def artifact(name: str, parts: list[dict[str, Any]]) -> dict[str, Any]:
    return {"artifactId": str(uuid.uuid4()), "name": name, "parts": parts}


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def make_task(
    artifacts: list[dict[str, Any]],
    *,
    state: str = "completed",
    context_id: Optional[str] = None,
    task_id: Optional[str] = None,
    status_message: Optional[str] = None,
) -> dict[str, Any]:
    """Build an A2A Task object."""
    status: dict[str, Any] = {"state": state, "timestamp": now_iso()}
    if status_message:
        status["message"] = {
            "role": "agent",
            "parts": [text_part(status_message)],
        }
    return {
        "id": task_id or str(uuid.uuid4()),
        "contextId": context_id or str(uuid.uuid4()),
        "status": status,
        "artifacts": artifacts,
    }


def agent_card(
    name: str,
    description: str,
    port: int,
    skills: list[dict[str, Any]],
    *,
    streaming: bool = False,
    requires_auth: bool = False,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Build an Agent Card. When ``requires_auth`` is set, advertises a bearer
    security scheme (this is how an A2A client learns it must send a token)."""
    card: dict[str, Any] = {
        "name": name,
        "description": description,
        "url": f"http://127.0.0.1:{port}/",
        "version": "1.0.0",
        "capabilities": {"streaming": streaming},
        "defaultInputModes": ["text", "data"],
        "defaultOutputModes": ["text", "data"],
        "skills": skills,
    }
    if requires_auth:
        card["securitySchemes"] = {
            "bearer": {"type": "http", "scheme": "bearer"}
        }
        card["security"] = [{"bearer": []}]
    if extra:
        card.update(extra)
    return card


# --------------------------------------------------------------------------- #
# Reading incoming messages
# --------------------------------------------------------------------------- #
def extract_text(message: dict[str, Any]) -> str:
    parts = message.get("parts", [])
    return " ".join(
        part.get("text", "")
        for part in parts
        if part.get("kind") == "text" or part.get("type") == "text"
    )


def extract_data(message: dict[str, Any]) -> dict[str, Any]:
    for part in message.get("parts", []):
        if part.get("kind") == "data" or part.get("type") == "data":
            return part.get("data", {})
    return {}


# --------------------------------------------------------------------------- #
# JSON-RPC app factory
# --------------------------------------------------------------------------- #
class A2AError(Exception):
    """Raise inside a handler to return a JSON-RPC error to the caller."""

    def __init__(self, message: str, code: int = -32000):
        super().__init__(message)
        self.code = code
        self.message = message


def _error(rpc_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code,
                                                       "message": message}}


def create_app(
    card: dict[str, Any],
    handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]],
    *,
    require_auth: Optional[str] = None,
) -> FastAPI:
    """Build a FastAPI app that serves the Agent Card and dispatches JSON-RPC
    methods to ``handlers`` (method name -> function(params) -> result).

    If ``require_auth`` is set, every JSON-RPC call must carry
    ``Authorization: Bearer <that token>`` or it is rejected with 401.
    """
    app = FastAPI(title=card["name"])

    @app.get("/.well-known/agent-card.json")
    def _agent_card() -> JSONResponse:
        return JSONResponse(card)

    @app.post("/")
    async def _jsonrpc(request: Request) -> JSONResponse:
        if require_auth is not None:
            header = request.headers.get("authorization", "")
            token = (
                header[7:] if header.lower().startswith("bearer ") else ""
            )
            if token != require_auth:
                return JSONResponse(
                    status_code=401,
                    content=_error(None, -32001,
                                   "Unauthorized: valid bearer token required"),
                )

        body = await request.json()
        rpc_id = body.get("id")
        method = body.get("method")
        handler = handlers.get(method)
        if handler is None:
            return JSONResponse(
                _error(rpc_id, -32601, f"Method '{method}' not supported")
            )
        try:
            result = handler(body.get("params", {}))
        except A2AError as exc:
            return JSONResponse(_error(rpc_id, exc.code, exc.message))
        return JSONResponse({"jsonrpc": "2.0", "id": rpc_id, "result": result})

    return app


def run(app: FastAPI, port: int) -> None:
    """Serve an app on localhost (127.0.0.1 — not exposed to the network)."""
    uvicorn.run(app, host="127.0.0.1", port=port)


# --------------------------------------------------------------------------- #
# Long-running tasks: a time-based plan the client polls via tasks/get
# --------------------------------------------------------------------------- #
@dataclass
class TimedTask:
    """A task whose state advances over wall-clock time.

    ``plan`` is an ordered list of steps ``{after, state, note, artifacts}``.
    ``snapshot()`` returns the latest step whose ``after`` seconds have
    elapsed since creation — so a poller sees the task progress on its own.
    """

    task_id: str
    context_id: str
    plan: list[dict[str, Any]]
    created_at: float = field(default_factory=time.time)

    def snapshot(self) -> dict[str, Any]:
        elapsed = time.time() - self.created_at
        current = self.plan[0]
        for step in self.plan:
            if step["after"] <= elapsed:
                current = step
        return make_task(
            current.get("artifacts", []),
            state=current["state"],
            context_id=self.context_id,
            task_id=self.task_id,
            status_message=current.get("note"),
        )


class TaskStore:
    """In-memory registry of TimedTasks keyed by task id."""

    def __init__(self) -> None:
        self._tasks: dict[str, TimedTask] = {}

    def start(self, plan: list[dict[str, Any]],
              context_id: Optional[str] = None) -> TimedTask:
        task = TimedTask(
            task_id=str(uuid.uuid4()),
            context_id=context_id or str(uuid.uuid4()),
            plan=plan,
        )
        self._tasks[task.task_id] = task
        return task

    def snapshot(self, task_id: str) -> dict[str, Any]:
        task = self._tasks.get(task_id)
        if task is None:
            raise A2AError(f"Task '{task_id}' not found", code=-32602)
        return task.snapshot()
