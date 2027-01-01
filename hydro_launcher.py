"""Command-line launcher for Hydro."""

import argparse

from hydro_auth import require_token
from hydro_versions import get_version


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hydro", description="Run Hydro")
    parser.add_argument("--version", action="version", version=f"%(prog)s {get_version()}")
    parser.add_argument("--check-auth", action="store_true", help="verify authentication configuration")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.check_auth:
        require_token()
        print("Authentication configured")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
