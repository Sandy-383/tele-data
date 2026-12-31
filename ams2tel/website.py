"""The race pages as a website, served by the lap server for people without the program.

Everybody signs in with their own driver key. The browser then keeps a pass made
from the key, not the key itself, so the pass can never upload laps. Besides looking,
it can only manage championships and the driver's own picture.
"""
import gzip
import hashlib
import hmac
import io
import json
import re
from http.cookies import CookieError, SimpleCookie

from . import events
from .library import MAX_LAP_BYTES, check_columns
from .pictures import MAX_REQUEST, picture_type
from .server import STATIC, WEB
from .tracks import Tracks

COOKIE = "ams2_pass"
YEAR = 365 * 24 * 3600
ONE = re.compile(r"^/site/(laps|track)/([0-9]{8}-[0-9]{6}-[0-9]{6})$")
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'self'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex",
}


def read_wish(request, driver, kept, most):
    """Carries out a posted change to championships or pictures. Returns the answer and its status."""
    try:
        length = int(request.headers.get("Content-Length", 0))
        if not 0 < length <= most:
            request.close_connection = True
            raise ValueError("bad size")
        kept.change(driver, json.loads(request.rfile.read(length)))
    except PermissionError as error:
        return {"error": str(error)}, 403
    except json.JSONDecodeError:
        return {"error": "bad request"}, 400
    except (ValueError, KeyError) as error:
        return {"error": str(error)}, 400
    return kept.list(driver), 200


def make_pass(key):
    return hmac.new(key.encode(), b"ams2 website", hashlib.sha256).hexdigest()


class Website:
    def __init__(self, store):
        self.store = store
        self.tracks = Tracks(self.columns)
        self._list = (None, None, None)       # number of laps, laps, packed reply

    def handles(self, path):
        return path in STATIC or path.startswith("/site/")

    def columns(self, lap_id):
        with gzip.GzipFile(fileobj=io.BytesIO(self.store.body(lap_id).read_bytes())) as stream:
            data = json.loads(stream.read(MAX_LAP_BYTES))["data"]
        check_columns(data)
        return data

    def laps(self):
        """Every lap with its race. Saved laps never change, so a new count means new laps."""
        with self.store.lock:
            metas = list(self.store.metas.values())
        if self._list[0] != len(metas):
            found = events.assign(metas)
            laps = [dict(m, shared=True, event=found.get(m["id"])) for m in metas]
            laps.sort(key=lambda m: m["id"], reverse=True)
            self._list = (len(metas), laps, gzip.compress(json.dumps(laps).encode()))
        return self._list[1], self._list[2]

    def driver(self, request):
        try:
            cookie = SimpleCookie(request.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return None
        found = None
        for key, driver in list(self.store.drivers.items()):
            if cookie and hmac.compare_digest(make_pass(key).encode(), cookie.value.encode()):
                found = driver
        return found

    def _reply(self, request, status, body=b"", content_type="application/json", **headers):
        request.send_response(status)
        for name, value in {**HEADERS, "Content-Type": content_type, "Content-Length": str(len(body)),
                            "Cache-Control": "no-store", **headers}.items():
            request.send_header(name.replace("_", "-"), value)
        request.end_headers()
        request.wfile.write(body)

    def _json(self, request, value, status=200, **headers):
        self._reply(request, status, json.dumps(value).encode(), **headers)

    def _cookie(self, value, age):
        return f"{COOKIE}={value}; Max-Age={age}; Path=/site; Secure; HttpOnly; SameSite=Strict"

    def _pictures(self, driver):
        return {"pictures": self.store.pictures.list(driver), "suits": self.store.pictures.list_suits(), "me": driver["name"], "error": None}

    def get(self, request, path):
        if path in STATIC:
            name, content_type = STATIC[path]
            body = (WEB / name).read_bytes()
            if path == "/":
                body = body.replace(b"<body>", b'<body class="site">', 1)
            return self._reply(request, 200, body, content_type)
        driver = self.driver(request)
        if not driver:
            return self._json(request, {"error": "Please sign in."}, 401)
        if path == "/site/me":
            return self._json(request, {"name": driver["name"]})
        if path == "/site/championships":
            return self._json(request, {"list": self.store.championships.list(driver), "error": None})
        if path == "/site/pictures":
            return self._json(request, self._pictures(driver))
        if path.startswith("/site/picture/"):
            picture = self.store.pictures.get(path.removeprefix("/site/picture/"))
            if not picture:
                return self._json(request, {"error": "not found"}, 404)
            return self._reply(request, 200, picture, picture_type(picture), **{"Cache-Control": f"private, max-age={YEAR}, immutable"})
        laps, packed = self.laps()
        if path == "/site/laps":
            return self._reply(request, 200, packed, Content_Encoding="gzip")
        match = ONE.match(path)
        meta = match and next((m for m in laps if m["id"] == match[2]), None)
        if not meta:
            return self._json(request, {"error": "not found"}, 404)
        try:
            value = ({"meta": meta, "data": self.columns(meta["id"])} if match[1] == "laps"
                     else self.tracks.get(laps, meta["id"]))
        except (OSError, EOFError, ValueError, KeyError, TypeError):
            return self._json(request, {"error": "that lap is damaged"}, 502)
        self._reply(request, 200, gzip.compress(json.dumps(value).encode(), 5), Content_Encoding="gzip")

    def post(self, request, path):
        # The custom header stops other websites from signing you in or out.
        if request.headers.get("X-Telemetry") != "1":
            return self._json(request, {"error": "forbidden"}, 403)
        if path == "/site/logout":
            return self._json(request, {"ok": True}, Set_Cookie=self._cookie("", 0))
        if path == "/site/championships":
            driver = self.driver(request)
            if not driver:
                return self._json(request, {"error": "Please sign in."}, 401)
            answer, status = read_wish(request, driver, self.store.championships, 2000)
            return self._json(request, {"list": answer, "error": None} if status == 200 else answer, status)
        if path == "/site/pictures":
            driver = self.driver(request)
            if not driver:
                return self._json(request, {"error": "Please sign in."}, 401)
            answer, status = read_wish(request, driver, self.store.pictures, MAX_REQUEST)
            return self._json(request, self._pictures(driver) if status == 200 else answer, status)
        if path != "/site/login":
            return self._json(request, {"error": "not found"}, 404)
        try:
            length = int(request.headers.get("Content-Length", 0))
            if not 0 < length <= 1000:
                raise ValueError
            key = json.loads(request.rfile.read(length))["key"].strip()
            driver = self.store.driver_for(key)
        except (ValueError, KeyError, TypeError, AttributeError):
            driver = None
        if not driver:
            return self._json(request, {"error": "That key is not known. Copy it again, or ask the admin for it."}, 401)
        self._json(request, {"name": driver["name"]}, Set_Cookie=self._cookie(make_pass(key), YEAR))
