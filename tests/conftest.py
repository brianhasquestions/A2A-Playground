"""Shared pytest fixtures.

Agents live in their own directories as ``main.py`` (Demos 1 & 2) or as named
modules under ``examples/``. They aren't a package and several share a
basename, so we load each by path under a unique module name to avoid pytest's
duplicate-basename import clash.

The ``serve`` fixture runs an app on a real localhost port in a background
thread, so the example integration tests exercise the real HTTP wire (auth
headers, multi-hop calls, task polling) exactly as a user would.
"""

import contextlib
import importlib.util
import os
import pathlib
import sys
import threading
import time

import pytest
import uvicorn

# Long-running examples read A2A_DEMO_STEP at import time; make the test runs
# fast by shrinking the per-stage delay before those modules load.
os.environ.setdefault("A2A_DEMO_STEP", "0.05")

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load(relpath: str, name: str):
    path = ROOT / relpath
    parent = str(path.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)  # let the module's sibling imports resolve
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --- Demos 1 & 2 ----------------------------------------------------------- #
@pytest.fixture(scope="session")
def weather():
    return _load("weather_agent/main.py", "weather_agent_main")


@pytest.fixture(scope="session")
def currency():
    return _load("currency_agent/main.py", "currency_agent_main")


@pytest.fixture(scope="session")
def kitchen():
    return _load("fastfood_agent/main.py", "fastfood_agent_main")


@pytest.fixture(scope="session")
def concierge():
    return _load("concierge/main.py", "concierge_main")


@pytest.fixture(scope="session")
def ordering():
    return _load("ordering_agent/main.py", "ordering_agent_main")


@pytest.fixture
def menu(kitchen, ordering):
    return ordering.build_menu_index({"menu": kitchen.menu_for_card()})


# --- examples/ ------------------------------------------------------------- #
@pytest.fixture(scope="session")
def premium():
    return _load("examples/auth/premium_agent.py", "premium_agent")


@pytest.fixture(scope="session")
def payment():
    return _load("examples/payment_chain/payment_agent.py", "payment_agent")


@pytest.fixture(scope="session")
def restaurant(payment):  # payment must load first (restaurant imports it)
    return _load("examples/payment_chain/restaurant_agent.py",
                 "restaurant_agent")


@pytest.fixture(scope="session")
def report():
    return _load("examples/long_running/report_agent.py", "report_agent")


@pytest.fixture(scope="session")
def vehicle():
    return _load("examples/taxi/vehicle_agent.py", "vehicle_agent")


# --- run an app on a real port in a background thread ----------------------- #
@contextlib.contextmanager
def _serve(app, port):
    config = uvicorn.Config(app, host="127.0.0.1", port=port,
                            log_level="warning")
    srv = uvicorn.Server(config)
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    try:
        deadline = time.time() + 10
        while not srv.started:
            if time.time() > deadline:
                raise RuntimeError(f"server on port {port} failed to start")
            time.sleep(0.02)
        yield
    finally:
        srv.should_exit = True
        thread.join(timeout=5)


@pytest.fixture
def serve():
    """Return a context manager: ``with serve(app, port): ...``"""
    return _serve
