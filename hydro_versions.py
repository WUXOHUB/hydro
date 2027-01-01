"""Version helpers for Hydro."""

__version__ = "0.1.0"


def get_version() -> str:
    """Return the current Hydro version."""
    return __version__


def parse_version(version: str) -> tuple[int, int, int]:
    """Parse a semantic version with major, minor, and patch components."""
    parts = version.strip().lstrip("v").split(".")
    if len(parts) != 3:
        raise ValueError(f"Invalid version: {version!r}")

    try:
        return tuple(int(part) for part in parts)  # type: ignore[return-value]
    except ValueError as exc:
        raise ValueError(f"Invalid version: {version!r}") from exc
