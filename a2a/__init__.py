"""a2a — a tiny shared helper library for the Agent2Agent protocol demos.

Demos 1 & 2 (the concierge and fast-food agents) hand-roll the A2A wire format
from scratch so you can see every byte. The richer scenarios under
``examples/`` build on this small helper instead, so each one stays short and
focuses on a single new idea (auth, multi-hop chains, long-running tasks).
"""

from . import client, config, server

__all__ = ["client", "config", "server"]
