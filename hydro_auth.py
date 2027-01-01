"""Authentication helpers for Hydro."""

import os

ENV_TOKEN = "HYDRO_TOKEN"


def get_token() -> str | None:
    """Read the Hydro API token from the environment."""
    return os.environ.get(ENV_TOKEN)


def require_token() -> str:
    """Return the configured token or raise a clear configuration error."""
    token = get_token()
    if not token:
        raise RuntimeError(f"{ENV_TOKEN} is not set")
    return token
