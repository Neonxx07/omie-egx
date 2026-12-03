"""``omie-web migrate`` · ``omie-web serve`` — local only, by construction."""

from __future__ import annotations

import argparse

from omie_web.settings import BIND_HOST, PUBLIC_SITE_ENABLED, load_settings

__all__ = ["main"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="omie-web")
    parser.add_argument("command", choices=["migrate", "serve"])
    args = parser.parse_args(argv)
    settings = load_settings()

    if args.command == "migrate":
        from omie_web.db import migrate

        migrate(settings.database_url)
        print("application database at the latest schema")
        return 0

    assert PUBLIC_SITE_ENABLED is False
    import uvicorn

    from omie_web.app import create_app

    print(f"OMIE local site: http://{BIND_HOST}:{settings.port}  (owner-only; not published)")
    uvicorn.run(create_app(settings), host=BIND_HOST, port=settings.port, log_level="warning",
                server_header=False, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
