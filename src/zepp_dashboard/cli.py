"""Command line entry point: store Zepp credentials or serve the dashboard."""

import argparse
import getpass
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

from huami_token.zepp import ZeppSession
from loguru import logger

from zepp_dashboard import credentials, server
from zepp_dashboard.zepp_api import ZeppApi

# huami-token logs session tokens at debug level; keep them off the console.
logger.disable("huami_token")


def login() -> None:
    email = input("Zepp account email: ").strip()
    password = getpass.getpass("Zepp password (input hidden): ")
    # Verify before storing, so a typo doesn't burn login attempts on every dashboard start.
    ZeppSession(email, password).login()
    credentials.save(email, password)
    print("Login verified. Credentials saved to Windows Credential Manager.")


def serve(port: int) -> None:
    """Start the dashboard and open it; if it's already running, just open it."""
    url = f"http://127.0.0.1:{port}"
    if is_running(url):
        webbrowser.open(url)
        return
    api = ZeppApi(*credentials.load())
    http_server = server.create(api, port)
    print(f"Dashboard running at {url} (Ctrl+C or close this window to stop)")
    webbrowser.open(url)
    try:
        http_server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        api.logout()


def is_running(url: str) -> bool:
    try:
        urlopen(url, timeout=1).close()
    except URLError:
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(prog="zepp-dashboard", description="Dashboard of Zepp health data.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="verify and store your Zepp email and password")
    serve_parser = commands.add_parser("serve", help="run the dashboard web server")
    serve_parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if args.command == "login":
        login()
    elif args.command == "serve":
        serve(args.port)
