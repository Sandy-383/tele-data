"""Developer mode, in a browser:  python run.py   (normal use is the .exe)"""
import argparse
import time
import webbrowser

from ams2tel.service import Service
from ams2tel.settings import default_data_dir


def main():
    parser = argparse.ArgumentParser(description="Automobilista 2 telemetry")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--data", default=str(default_data_dir()), help="folder for laps and settings")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    service = Service(args.data, args.port)
    service.start()
    print(f"Telemetry: {service.url}\nData is kept in {args.data}\nPress Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(service.url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        service.stop()


if __name__ == "__main__":
    main()
