"""Starts the recorder, the sync with Cloudflare and the local server together."""
import threading

from .library import Library
from .recorder import Recorder, run_forever
from .server import make_server
from .settings import Settings
from .shared_memory import Reader


class Service:
    def __init__(self, data_dir, port=0):
        settings = Settings(data_dir)
        self.library = Library(data_dir, settings)
        self.recorder = Recorder(self.library.lap_dir, lambda: settings.values["gameName"])
        self.server = make_server(self.recorder, self.library, port)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        self._stop = threading.Event()
        self._threads = [
            threading.Thread(target=run_forever, args=(self.recorder, Reader(), self._stop)),
            threading.Thread(target=self.library.run, args=(self._stop,), daemon=True),
            threading.Thread(target=self.server.serve_forever, daemon=True),
        ]

    def start(self):
        for thread in self._threads:
            thread.start()

    def stop(self):
        self._stop.set()
        self.library.wake.set()
        self._threads[0].join(5)          # lets the recorder save the last lap
        self.server.shutdown()
        self.server.server_close()
