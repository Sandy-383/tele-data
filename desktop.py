"""The Windows program: the telemetry screen in its own window."""
import ctypes

import webview

from ams2tel.service import Service
from ams2tel.settings import default_data_dir

TITLE = "AMS2 Telemetry"


def main():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, "AMS2TelemetryRunning")
    if ctypes.get_last_error() == 183:      # two copies would record every lap twice
        ctypes.windll.user32.MessageBoxW(None, f"{TITLE} is already open.", TITLE, 0x40)
        return
    service = Service(default_data_dir())
    service.start()
    webview.create_window(TITLE, service.url, width=1350, height=900, min_size=(800, 600))
    try:
        webview.start()                     # returns when the window is closed
    finally:
        service.stop()


if __name__ == "__main__":
    main()
