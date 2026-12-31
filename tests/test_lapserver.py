import base64
import gzip
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))
from cloud_check import check_sharing, pc
from ams2tel.library import CloudError
from lapserver import Store, make_lap_server
from test_telemetry import record


class LapServerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        (self.folder / "drivers.json").write_text(json.dumps({
            "test-admin": {"name": "Admin", "admin": True},
            "test-friend": {"name": "Friend", "admin": False}}))
        self.start()

    def start(self, port=0):
        self.store = Store(self.folder)
        self.server = make_lap_server(self.store, port)
        self.port = self.server.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, method="GET", key="test-friend", body=None, headers={}):
        request = urllib.request.Request(self.url + path, body, {"Authorization": f"Bearer {key}", **headers}, method=method)
        try:
            with urllib.request.urlopen(request) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_sharing_between_drivers(self):
        check_sharing(self.url)

    def test_laps_survive_a_restart_and_wait_while_offline(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            record(Path(a) / "laps", 1)
            driver, friend = pc(a, "test-admin", self.url), pc(b, "test-friend", self.url)
            port = self.port
            self.server.shutdown()
            self.server.server_close()
            driver.sync()                                   # server laptop is off
            self.assertIn("Not synced", driver.status)
            self.assertEqual(len(driver.list()), 1)
            self.start(port)
            driver.sync()
            self.server.shutdown()
            self.server.server_close()
            self.start(port)                                # restarted: laps are on disk
            friend.sync()
            self.assertEqual([m["driver"] for m in friend.list()], ["Admin"])

    def test_bad_requests_are_refused(self):
        lap = "/api/laps/20260101-000000-000000"
        self.assertEqual(self.call("/api/laps", key="nope"), 401)
        self.assertEqual(self.call("/api/laps", key=""), 401)
        self.assertEqual(self.call("/api/laps/../drivers.json"), 404)
        self.assertEqual(self.call(lap, "PUT", body=b"x"), 400)
        self.assertEqual(self.call(lap, "PUT", body=b"x", headers={"X-Lap-Meta": "bnVsbA=="}), 400)
        self.assertEqual(self.call(lap), 404)

    def web(self, path, cookie="", body=None, header="1"):
        headers = {"Cookie": cookie, **({"X-Telemetry": header} if header else {})}
        request = urllib.request.Request(self.url + path, body, headers, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(request) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return response.status, raw, response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def sign_in(self, key):
        status, _, headers = self.web("/site/login", body=json.dumps({"key": key}).encode())
        self.assertEqual(status, 200)
        return headers["Set-Cookie"]

    def test_website_shows_laps_only_after_signing_in(self):
        with tempfile.TemporaryDirectory() as a:
            record(Path(a) / "laps", 2)
            driver = pc(a, "test-admin", self.url)
            driver.sync()
            lap = driver.list()[0]["id"]
            private = ["/site/me", "/site/laps", f"/site/laps/{lap}", f"/site/track/{lap}"]
            for path in private:
                for cookie in ("", "ams2_pass=", "ams2_pass=test-friend", "ams2_pass=\u00e9".encode().decode("latin-1")):
                    self.assertEqual(self.web(path, cookie)[0], 401, (path, cookie))
            self.assertIn(b'<body class="site">', self.web("/")[1])       # the empty page is public
            self.assertEqual(self.web("/app.js")[0], 200)

            full = self.sign_in(" test-friend ")
            for part in ("Secure", "HttpOnly", "SameSite=Strict"):
                self.assertIn(part, full)
            cookie = full.split(";")[0]
            self.assertNotIn("test-friend", cookie)
            self.assertEqual([self.web(p, cookie)[0] for p in private], [200] * 4)
            self.assertEqual(json.loads(self.web("/site/me", cookie)[1]), {"name": "Friend"})
            listed = json.loads(self.web("/site/laps", cookie)[1])
            self.assertEqual({m["driver"] for m in listed}, {"Admin"})
            shown, mine = json.loads(self.web(f"/site/laps/{lap}", cookie)[1]), driver.get(lap)
            self.assertEqual((shown["data"], shown["meta"]), (mine["data"], listed[0]))
            self.assertEqual(json.loads(self.web(f"/site/track/{lap}", cookie)[1]), driver.track(lap))

            # the pass can only look: it is not a key
            self.assertEqual(self.call("/api/laps", key=cookie.split("=")[1]), 401)
            self.assertEqual(self.web("/site/laps/20260101-000000-000000", cookie)[0], 404)
            self.assertEqual(self.web("/site/../drivers.json", cookie)[0], 404)
            record(Path(a) / "laps", 1)
            driver.sync()
            self.assertEqual(len(json.loads(self.web("/site/laps", cookie)[1])), 3)
            self.store.remove_driver("Friend")                            # signs them out too
            self.assertEqual(self.web("/site/laps", cookie)[0], 401)

    def test_website_refuses_bad_sign_ins(self):
        good = json.dumps({"key": "test-friend"}).encode()
        self.assertEqual(self.web("/site/login", body=good, header="")[0], 403)
        for body in (b"", b"x", b"[]", b"{}", b'{"key": 5}', b'{"key": ""}', b'{"key": "wrong"}',
                     b'{"key": "\\ud800"}', b'{"key": "' + b"x" * 2000 + b'"}'):
            self.assertEqual(self.web("/site/login", body=body)[0], 401, body[:20])
        self.assertIn("Max-Age=0", self.web("/site/logout", body=b"")[2]["Set-Cookie"])

    def test_championships(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            admin, friend = pc(a, "test-admin", self.url), pc(b, "test-friend", self.url)
            with self.assertRaises(CloudError):                  # not connected yet
                friend.change_championship({"action": "start"})
            for person in (admin, friend):
                person.sync()
                self.assertEqual(person.championships, {"list": [], "error": None})
            new = {"action": "start", "name": "  Winter   Cup ", "start": None, "points": "f1", "bonus": True}
            made = admin.change_championship(new)["list"][0]
            self.assertEqual((made["name"], made["by"], made["end"], made["canEdit"]), ("Winter Cup", "Admin", None, True))
            friend.sync()
            self.assertFalse(friend.championships["list"][0]["canEdit"])
            for wish in ({"action": "end", "id": made["id"]}, {"action": "delete", "id": made["id"]}, new, None, [], {},
                         {**new, "name": "x" * 61}, {**new, "name": " "}, {**new, "name": "a", "points": "z"},
                         {**new, "name": "a", "start": "1"}, {**new, "name": "a", "start": 9e12}, {**new, "name": "a", "start": True}):
                with self.assertRaises(CloudError):
                    friend.change_championship(wish)
            theirs = friend.change_championship({**new, "name": "Friends", "start": 1000.5, "bonus": "yes"})["list"][1]
            self.assertEqual((theirs["by"], theirs["start"], theirs["bonus"]), ("Friend", 1000, False))
            lap = "20260101-000000-000000"
            step = lambda who, **wish: next((c for c in who.change_championship(wish)["list"] if c["id"] == theirs["id"]), None)
            self.assertEqual(step(friend, action="skip", id=theirs["id"], lap=lap, on=True)["skipped"], [lap])
            self.assertEqual(step(friend, action="skip", id=theirs["id"], lap=lap, on=True)["skipped"], [lap])
            self.assertEqual(step(admin, action="skip", id=theirs["id"], lap=lap, on=False)["skipped"], [])
            with self.assertRaises(CloudError):
                step(friend, action="skip", id=theirs["id"], lap="../x", on=True)
            self.assertIsNotNone(step(friend, action="end", id=theirs["id"])["end"])
            self.assertIsNone(step(friend, action="reopen", id=theirs["id"])["end"])
            self.assertEqual(Store(self.folder).championships.items, self.store.championships.items)     # on disk
            self.assertIsNone(step(admin, action="delete", id=theirs["id"]))

            # the same on the website
            wish = json.dumps({"action": "end", "id": made["id"]}).encode()
            self.assertEqual(self.web("/site/championships", body=wish)[0], 401)
            friend_pass, admin_pass = (self.sign_in(k).split(";")[0] for k in ("test-friend", "test-admin"))
            self.assertEqual(self.web("/site/championships", friend_pass, wish)[0], 403)
            self.assertEqual(self.web("/site/championships", admin_pass, wish, header="")[0], 403)
            self.assertIsNotNone(json.loads(self.web("/site/championships", admin_pass, wish)[1])["list"][0]["end"])
            self.assertEqual(json.loads(self.web("/site/championships", friend_pass)[1])["list"][0]["name"], "Winter Cup")
            self.assertEqual(self.web("/site/championships", admin_pass, b"x" * 3000)[0], 400)
            self.assertEqual(self.call("/api/championships", "POST", "nope", wish), 401)

    def test_pictures(self):
        jpeg = lambda n: b"\xff\xd8\xff" + bytes([n]) * 500 + b"\xff\xd9"
        wish = lambda data: {"image": base64.b64encode(data).decode()}
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            admin, friend = pc(a, "test-admin", self.url), pc(b, "test-friend", self.url)
            with self.assertRaises(CloudError):                  # not connected yet
                friend.change_picture(wish(jpeg(1)))
            admin.sync()
            friend.sync()
            mine = friend.change_picture(wish(jpeg(1)))
            self.assertEqual((mine["me"], list(mine["pictures"]), mine["error"]), ("Friend", ["Friend"], None))
            # a name in the request is ignored: everybody changes only their own
            both = admin.change_picture({**wish(jpeg(2)), "name": "Friend"})["pictures"]
            self.assertEqual(both["Friend"], mine["pictures"]["Friend"])
            friend.sync()
            self.assertEqual(friend.picture(both["Admin"]), jpeg(2))
            self.assertEqual(friend.picture(both["Admin"] + "/full"), jpeg(2))      # no whole photo: the round part
            webp = b"RIFF\x00\x00\x00\x00WEBP" + b"w" * 400_000
            whole = admin.change_picture({**wish(jpeg(2)), "full": base64.b64encode(webp).decode()})["pictures"]
            self.assertNotEqual(whole["Admin"], both["Admin"])
            both = whole
            friend.sync()
            self.assertEqual((friend.picture(both["Admin"]), friend.picture(both["Admin"] + "/full")), (jpeg(2), webp))
            for bad in (wish(b"<svg onload=alert(1)>" * 20), wish(jpeg(1)[:-1]), wish(jpeg(1)[:-2] + b"x" * 150_000 + b"\xff\xd9"),
                        {**wish(jpeg(1)), "full": "eHh4"}, {**wish(jpeg(1)), "full": base64.b64encode(webp * 2).decode()},
                        {"image": "***"}, {"image": 5}, {}, [], None):
                with self.assertRaises(CloudError):
                    friend.change_picture(bad)
            for bad in ("../drivers.json", "..", "0" * 32, "pictures.json", "", both["Admin"] + "/x", both["Admin"] + "/../pictures.json"):
                self.assertIsNone(self.store.pictures.get(bad))
                self.assertIsNone(friend.picture(bad))
            self.assertEqual(Store(self.folder).pictures.items, both)               # on disk

            # the same on the website
            address = f"/site/picture/{both['Admin']}"
            body = json.dumps(wish(jpeg(3))).encode()
            for path in ("/site/pictures", address):
                self.assertEqual(self.web(path)[0], 401)
            self.assertEqual(self.web("/site/pictures", body=body)[0], 401)
            friend_pass = self.sign_in("test-friend").split(";")[0]
            self.assertEqual(self.web(address, friend_pass)[0], 200)
            self.assertEqual(self.web(address + "/full")[0], 401)
            self.assertEqual(self.web(address + "/full", friend_pass)[0], 200)
            self.assertEqual(self.web("/site/pictures", friend_pass, body, header="")[0], 403)
            answer = json.loads(self.web("/site/pictures", friend_pass, body)[1])
            self.assertEqual((answer["me"], answer["pictures"]["Admin"]), ("Friend", both["Admin"]))
            self.assertIsNone(self.store.pictures.get(both["Friend"]))              # the old one is gone
            self.assertEqual(self.web("/site/pictures", friend_pass, b"x" * 300_000)[0], 400)
            self.assertEqual(self.call("/api/pictures", "POST", "nope", body), 401)
            self.assertEqual(self.call(f"/api/picture/{both['Admin']}", key="nope"), 401)
            # background colours: chosen alone, together with a picture, and forgotten with it
            colours = ["#00a796", "#101012"]
            self.assertEqual(friend.change_picture({"suit": colours})["suits"], {"Friend": colours})
            admin.sync()
            self.assertEqual((admin.pictures()["suits"], list(admin.pictures()["pictures"])), ({"Friend": colours}, ["Admin", "Friend"]))
            for bad in ("red", ["#00a796"], ["#00a796", "url(x)"], ["#00a796", "#101012;"], [1, 2], {}):
                with self.assertRaises(CloudError):
                    friend.change_picture({"suit": bad})
            self.assertEqual(json.loads(self.web("/site/pictures", friend_pass)[1])["suits"], {"Friend": colours})
            self.assertEqual(Store(self.folder).pictures.suits, {"Friend": colours})            # on disk
            self.assertEqual(friend.change_picture({"suit": None})["suits"], {})
            self.assertEqual(friend.change_picture({**wish(jpeg(4)), "suit": colours})["suits"], {"Friend": colours})
            gone = friend.change_picture({"image": None})
            self.assertEqual((list(gone["pictures"]), gone["suits"]), (["Admin"], {}))

    def test_managing_drivers(self):
        key = self.store.add_driver("New")
        self.assertEqual(self.call("/api/me", key=key), 200)
        with self.assertRaises(ValueError):
            self.store.add_driver("new")
        self.store.remove_driver("New")
        self.assertEqual(self.call("/api/me", key=key), 401)
        with self.assertRaises(ValueError):
            self.store.remove_driver("Admin")


if __name__ == "__main__":
    unittest.main()
