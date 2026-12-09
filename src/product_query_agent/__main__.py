"""命令行入口：python -m product_query_agent [serve|demo]"""
import argparse
import asyncio

from .core.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m product_query_agent")
    parser.add_argument("command", nargs="?", default="serve", choices=["serve", "demo"])
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        from .api.app import app

        uvicorn.run(app, host=args.host, port=args.port, log_level=settings.log_level.lower())
    else:
        from .demo import run_local_demo

        asyncio.run(run_local_demo())


if __name__ == "__main__":
    main()
