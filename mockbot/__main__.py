"""Start the mock chatbot: ``python -m mockbot [--host 0.0.0.0] [--port 8765]``."""

import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the ShopBot mock chatbot")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    uvicorn.run("mockbot.app:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
