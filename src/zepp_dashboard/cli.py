"""Command line entry point: store Zepp credentials or serve the dashboard."""

import argparse
import getpass
import webbrowser
from urllib.error import URLError
from urllib.request import urlopen

from loguru import logger

from zepp_dashboard import credentials, server, settings
from zepp_dashboard.zepp_api import ZeppApi, log_in

# huami-token logs session tokens at debug level; keep them off the console.
logger.disable("huami_token")


def login() -> None:
    email = input("Zepp account email: ").strip()
    password = getpass.getpass("Zepp password (input hidden): ")
    # Verify before storing, so a typo doesn't burn login attempts on every dashboard start.
    log_in(email, password)
    credentials.save(email, password)
    print("Login verified. Credentials saved to Windows Credential Manager.")


def set_zones(lower_bounds: list[int]) -> None:
    settings.save_zones(lower_bounds)
    print(f"All workouts now use zones 1 to {len(lower_bounds)} from {', '.join(map(str, lower_bounds))} bpm.")


def serve(port: int) -> None:
    """Start the dashboard and open it; if it's already running, just open it."""
    url = f"http://127.0.0.1:{port}"
    if is_running(url):
        webbrowser.open(url)
        return
    http_server = server.create(ZeppApi(), port)
    print(f"Dashboard running at {url} (Ctrl+C or close this window to stop)")
    webbrowser.open(url)
    try:
        http_server.serve_forever()
    except KeyboardInterrupt:
        pass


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
    zones_parser = commands.add_parser("zones", help="use your own heart rate zones for all workouts")
    zones_parser.add_argument("bpm", type=int, nargs="*", help="the lowest bpm of zones 1 to 5 or 1 to 7; none to use Zepp's zones")
    args = parser.parse_args()

    if args.command == "login":
        login()
    elif args.command == "serve":
        serve(args.port)
    elif not args.bpm:
        settings.reset_zones()
        print("Workouts now use the zones Zepp stored with them.")
    elif len(args.bpm) in (5, 7) and args.bpm[0] > 0 and args.bpm == sorted(set(args.bpm)):
        set_zones(args.bpm)
    else:
        zones_parser.error("give the lowest bpm of zones 1 to 5 or 1 to 7, in ascending order")
