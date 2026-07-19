"""Configuration loading for the A2A demos.

Credentials (your Anthropic API key) are read from a **gitignored config
file** — ``config.toml`` at the repo root — rather than from source or a shell
export. Copy ``config.example.toml`` to ``config.toml`` and fill it in.

Note: a plaintext config file on disk is fine for a local demo, but it is not
a secrets manager. For anything real, inject the key from your platform's
secret store / OS keychain / CI secret rather than committing it anywhere.

Resolution order for the API key:
    1. ``[anthropic] api_key`` in config.toml
    2. the ANTHROPIC_API_KEY environment variable (handy for CI)
"""

import functools
import os
import tomllib
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("A2A_CONFIG", REPO_ROOT / "config.toml"))

DEFAULT_MODEL = "claude-opus-4-8"


@functools.lru_cache(maxsize=1)
def load_config() -> dict[str, Any]:
    """Parse config.toml if it exists; otherwise return an empty config."""
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "rb") as handle:
            return tomllib.load(handle)
    return {}


def get_api_key() -> Optional[str]:
    """The Anthropic API key from config.toml, or the env var, or None."""
    key = load_config().get("anthropic", {}).get("api_key")
    key = key or os.environ.get("ANTHROPIC_API_KEY")
    return key or None


def get_model(default: str = DEFAULT_MODEL) -> str:
    """The model id from config.toml, or the A2A_MODEL env var, or default."""
    model = load_config().get("anthropic", {}).get("model")
    return model or os.environ.get("A2A_MODEL") or default
