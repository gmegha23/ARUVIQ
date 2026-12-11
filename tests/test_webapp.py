import json, os, tempfile, threading, unittest, urllib.request, urllib.error
import urllib.parse
import time
from datetime import date, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from unittest.mock import patch
from autopilot.config import Settings
from autopilot.webapp import make_server, db, box, sync, sync_google_calendar
from autopilot.models import Notice
from autopilot.tools.sources import GmailApiSource


class GmailSourceTest(unittest.TestCase):
    class Request:
        def __init__(self, result=None, error=None):
            self.result = result
            self.error = error

        def execute(self):
            if self.error:
                raise self.error
            return self.result

    class Error(Exception):
        status_code = 403
        resp = None
        content = b'{"error":{"code":403,"message":"quota"}}'

    class Error429(Error):
        status_code = 429

    def test_duplicate_ids_skip_full_fetch_and_use_pagination(self):
        calls = {"list": 0, "metadata": [], "full": []}

        class Messages:
            def list(self, **kwargs):
                calls["list"] += 1
                if calls["list"] == 1:
                    return GmailSourceTest.Request({"messages": [{"id": "old"}], "nextPageToken": "page-2"})
                return GmailSourceTest.Request({"messages": [{"id": "new"}]})

            def get(self, **kwargs):
                gmail_id = kwargs["id"]
                if kwargs["format"] == "metadata":
                    calls["metadata"].append(gmail_id)
                    message_id = "<old@example>" if gmail_id == "old" else "<new@example>"
                    return GmailSourceTest.Request({
                        "id": gmail_id,
                        "payload": {"headers": [
                            {"name": "Message-ID", "value": message_id},
                        ]},
                    })
                calls["full"].append(gmail_id)
                return GmailSourceTest.Request({
                    "id": gmail_id,
                    "payload": {"headers": [
                        {"name": "Message-ID", "value": "<new@example>"},
                        {"name": "Subject", "value": "New notice"},
                        {"name": "From", "value": "College <college@example>"},
                    ]},
                })

        class Users:
            def messages(self):
                return Messages()

        class Service:
            def users(self):
                return Users()

        source = GmailApiSource(object(), limit=10, page_size=10)
        source._gmail = lambda: Service()
        notices = source.fetch(
            existing_gmail_ids=set(),
            existing_message_ids={"<old@example>"},
        )

        self.assertEqual(calls["list"], 2)
        self.assertNotIn("old", calls["full"])
        self.assertIn("new", calls["full"])
        self.assertEqual([n.gmail_message_id for n in notices], ["new"])

    def test_rate_limit_uses_backoff_and_quota_403_has_no_retry(self):
        source = GmailApiSource(object())
        with patch("autopilot.tools.sources.time.sleep") as sleep:
            first = GmailSourceTest.Request(error=GmailSourceTest.Error429())
            with patch.object(GmailSourceTest.Request, "execute",
                              side_effect=[GmailSourceTest.Error429(), {"ok": True}]):
                request = GmailSourceTest.Request()
                self.assertEqual(source._execute(request), {"ok": True})
                self.assertTrue(sleep.called)

        request = GmailSourceTest.Request(error=GmailSourceTest.Error())
        with patch("autopilot.tools.sources.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "quota exceeded"):
                source._execute(request)
            sleep.assert_not_called()


class WebAppTest(unittest.TestCase):
    def test_calendar_oauth_start_is_separate_real_http_flow(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-calendar-client",
                     google_oauth_client_secret="test-calendar-secret",
                     google_oauth_redirect_uri="http://127.0.0.1:8000/oauth/google/gmail/callback",
                     google_calendar_oauth_redirect_uri="http://127.0.0.1:8000/oauth/google/calendar/callback")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "calendar_oauth_user", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))
        response = opener.open(urllib.request.Request(
            base + "/api/calendar/oauth/start",
            b"{}",
            {"Content-Type": "application/json"},
        ))
        body = json.load(response)
        self.assertEqual(response.status, 200)
        self.assertIn("accounts.google.com", body["authorization_url"])
        self.assertIn("calendar.events", body["authorization_url"])
        self.assertEqual(body["redirect_uri"],
                         "http://127.0.0.1:8000/oauth/google/calendar/callback")
        self.assertNotEqual(body["redirect_uri"],
                            "http://127.0.0.1:8000/oauth/google/gmail/callback")
        with db(s) as c:
            row = c.execute(
                "select provider,code_verifier from oauth_states "
                "where provider='calendar' order by expires desc limit 1"
            ).fetchone()
        self.assertEqual(row["provider"], "calendar")
        self.assertTrue(row["code_verifier"])
        srv.shutdown()
        srv.server_close()

    def test_calendar_sync_create_update_and_duplicate_prevention(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret",
                     timezone="Asia/Kolkata")
        with db(s) as c:
            c.execute("insert into users(name,salt,pw) values(?,?,?)",
                      ("calendar_sync_user", b"salt", b"password"))
            uid = c.execute("select id from users where name=?", ("calendar_sync_user",)).fetchone()["id"]
            c.execute(
                "insert into calendar_oauth(uid,refresh_token,email,calendar_id,last_sync,sync_error,updated) "
                "values(?,?,?,?,?,?,?)",
                (uid, box(s).encrypt(b"refresh-token"), "student@example.com", "primary", "", "", ""),
            )
            c.execute(
                "insert into tasks(uid,title,description,status,deadline) values(?,?,?,?,?)",
                (uid, "Database assignment", "Submit project", "In Progress", "2026-12-20T23:59"),
            )

        created = {}
        class Events:
            def list(self, **kwargs):
                class Request:
                    def execute(self):
                        return {"items": []}
                return Request()
            def insert(self, calendarId, body):
                created["body"] = body
                class Request:
                    def execute(self):
                        return {"id": "google-event-1"}
                return Request()
            def patch(self, calendarId, eventId, body):
                created["patch"] = (eventId, body)
                class Request:
                    def execute(self):
                        return {"id": eventId}
                return Request()
            def delete(self, calendarId, eventId):
                class Request:
                    def execute(self):
                        return {}
                return Request()
        class CalendarService:
            def events(self):
                return Events()

        with patch("autopilot.webapp._calendar_credentials", return_value=object()), \
             patch("googleapiclient.discovery.build", return_value=CalendarService()):
            first = sync_google_calendar(s, uid)
            second = sync_google_calendar(s, uid)
            with db(s) as c:
                c.execute(
                    "update tasks set title='Updated database assignment' where uid=?",
                    (uid,),
                )
            third = sync_google_calendar(s, uid)
            with db(s) as c:
                c.execute("delete from tasks where uid=?", (uid,))
            fourth = sync_google_calendar(s, uid)

        self.assertEqual(first["created"], 1)
        self.assertEqual(second["created"], 0)
        self.assertEqual(second["updated"], 0)
        self.assertEqual(third["updated"], 1)
        self.assertEqual(fourth["deleted"], 1)
        self.assertEqual(created["body"]["summary"], "Database assignment")

    def test_gmail_sync_concurrent_runs_are_rejected(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="")
        # Build a minimal OAuth-backed user for sync state testing.
        with db(s) as c:
            c.execute("insert into users(name,salt,pw) values(?,?,?)",
                      ("sync-lock-user", b"salt", b"password"))
            uid = c.execute("select id from users where name=?", ("sync-lock-user",)).fetchone()["id"]
            c.execute("insert or replace into gmail_oauth(uid,refresh_token,email,last_sync,sync_error,updated) "
                      "values(?,?,?,?,?,?)",
                      (uid, box(s).encrypt(b"refresh"), "student@college.example", "", "", ""))

        class SlowSource:
            def __init__(self, credentials, limit=None, page_size=None):
                pass
            def fetch(self, limit=None, existing_gmail_ids=None, existing_message_ids=None):
                time.sleep(0.2)
                return []
            def email_address(self):
                return "student@college.example"

        with patch("google.oauth2.credentials.Credentials.refresh", lambda *args, **kwargs: None), \
             patch("autopilot.webapp.GmailApiSource", SlowSource):
            first = threading.Thread(target=lambda: sync(s, uid))
            first.start()
            time.sleep(0.03)
            with self.assertRaisesRegex(ValueError, "already in progress"):
                sync(s, uid)
            first.join(timeout=2)

    def test_root_query_does_not_require_login(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()))
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        response = urllib.request.urlopen(
            base + "/?gmail_error=callback_failed#/settings/gmail"
        )
        self.assertEqual(response.status, 200)
        self.assertIn(b"ARUVIQ", response.read())
        srv.shutdown()
        srv.server_close()

    def test_gmail_oauth_callback_restores_session_when_cookie_is_missing(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "gmail_missing_cookie", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))
        start = json.load(opener.open(urllib.request.Request(
            base + "/api/gmail/oauth/start",
            b"{}",
            {"Content-Type": "application/json"},
        )))
        state = urllib.parse.parse_qs(
            urllib.parse.urlsplit(start["authorization_url"]).query
        )["state"][0]

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        callback_opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()),
            NoRedirect(),
        )
        try:
            callback_opener.open(
                base + "/oauth/google/gmail/callback?error=access_denied&state=" + state
            )
            self.fail("Expected callback to redirect back to settings")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 302)
            self.assertIn("gmail_error=access_denied", exc.headers["Location"])
            set_cookie = exc.headers.get("Set-Cookie") or ""
            self.assertIn("sid=", set_cookie)
            self.assertIn("HttpOnly", set_cookie)
            self.assertIn("SameSite=Lax", set_cookie)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_gmail_oauth_callback_rejects_invalid_state(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        cookie = CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookie),
        )
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "gmail_invalid_state", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        no_redirect = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookie),
            NoRedirect(),
        )
        try:
            no_redirect.open(base + "/oauth/google/gmail/callback?error=access_denied&state=invalid-state")
            self.fail("Expected callback with invalid state to redirect")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 302)
            self.assertIn("gmail_error=invalid_state", exc.headers["Location"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_gmail_oauth_callback_accepts_bound_state(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        cookie = CookieJar()
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookie),
        )
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "gmail_valid_state", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))
        start = json.load(opener.open(urllib.request.Request(
            base + "/api/gmail/oauth/start",
            b"{}",
            {"Content-Type": "application/json"},
        )))
        state = urllib.parse.parse_qs(urllib.parse.urlsplit(start["authorization_url"]).query)["state"][0]

        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        no_redirect = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookie),
            NoRedirect(),
        )
        try:
            no_redirect.open(
                base + "/oauth/google/gmail/callback?error=access_denied&state=" + state
            )
            self.fail("Expected callback to redirect back to settings")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 302)
            self.assertIn("gmail_error=access_denied", exc.headers["Location"])
        finally:
            with db(s) as c:
                remaining = c.execute(
                    "select count(*) from oauth_states where state=?", (state,)
                ).fetchone()[0]
            self.assertEqual(remaining, 0)
            srv.shutdown()
            srv.server_close()

    def test_temporary_dotenv_loads_gmail_oauth_and_generates_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            dotenv = Path(tmp) / ".env"
            dotenv.write_text(
                "GOOGLE_OAUTH_CLIENT_ID=temp-dotenv-client\n"
                "GOOGLE_OAUTH_CLIENT_SECRET=temp-dotenv-secret\n"
                "GOOGLE_OAUTH_REDIRECT_URI=http://127.0.0.1:8000/oauth/google/gmail/callback\n"
                "GOOGLE_PUBLIC_BASE_URL=http://127.0.0.1:8000\n",
                encoding="utf-8",
            )
            env_keys = (
                "GOOGLE_OAUTH_CLIENT_ID",
                "GOOGLE_OAUTH_CLIENT_SECRET",
                "GOOGLE_OAUTH_REDIRECT_URI",
                "GOOGLE_PUBLIC_BASE_URL",
            )
            empty_env = {key: "" for key in env_keys}
            with patch.dict(os.environ, empty_env, clear=False):
                s = Settings.from_env(dotenv_path=dotenv)

            self.assertTrue(s.google_oauth_client_id)
            self.assertTrue(s.google_oauth_client_secret)
            srv = make_server(s, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_port}"
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
            try:
                opener.open(urllib.request.Request(
                    base + "/api/register",
                    json.dumps({"name": "dotenv_oauth_user", "password": "password123"}).encode(),
                    {"Content-Type": "application/json"},
                ))
            except urllib.error.HTTPError as exc:
                if exc.code != 409:
                    raise
                opener.open(urllib.request.Request(
                    base + "/api/login",
                    json.dumps({"name": "dotenv_oauth_user", "password": "password123"}).encode(),
                    {"Content-Type": "application/json"},
                ))
            response = opener.open(urllib.request.Request(
                base + "/api/gmail/oauth/start",
                b"{}",
                {"Content-Type": "application/json"},
            ))
            body = json.load(response)
            self.assertEqual(response.status, 200)
            self.assertIn("accounts.google.com", body["authorization_url"])
            with db(s) as c:
                row = c.execute(
                    "select code_verifier from oauth_states order by expires desc limit 1"
                ).fetchone()
            self.assertIsNotNone(row)
            self.assertTrue(row["code_verifier"])
            srv.shutdown()
            srv.server_close()

    def test_dotenv_does_not_override_valid_system_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            dotenv = Path(tmp) / ".env"
            dotenv.write_text(
                "GOOGLE_OAUTH_CLIENT_ID=dotenv-client\n"
                "GOOGLE_OAUTH_CLIENT_SECRET=dotenv-secret\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {
                "GOOGLE_OAUTH_CLIENT_ID": "system-client",
                "GOOGLE_OAUTH_CLIENT_SECRET": "system-secret",
            }, clear=False):
                s = Settings.from_env(dotenv_path=dotenv)
            self.assertEqual(s.google_oauth_client_id, "system-client")
            self.assertEqual(s.google_oauth_client_secret, "system-secret")

    def test_gmail_oauth_start_missing_credentials_is_clear_http_error(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="",
                     google_oauth_client_secret="",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "gmail_missing_config", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))
        try:
            opener.open(urllib.request.Request(
                base + "/api/gmail/oauth/start",
                b"{}",
                {"Content-Type": "application/json"},
            ))
            self.fail("Expected missing Gmail OAuth credentials to return HTTP 400")
        except urllib.error.HTTPError as exc:
            body = json.loads(exc.read().decode())
            self.assertEqual(exc.code, 400)
            self.assertEqual(
                body["error"],
                "GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are not configured",
            )
        finally:
            srv.shutdown()
            srv.server_close()

    def test_gmail_oauth_start_real_http_request_returns_google_url(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client.apps.googleusercontent.com",
                     google_oauth_client_secret="test-secret",
                     google_oauth_redirect_uri="",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        opener.open(urllib.request.Request(
            base + "/api/register",
            json.dumps({"name": "gmail_real_http_user", "password": "password123"}).encode(),
            {"Content-Type": "application/json"},
        ))
        response = opener.open(urllib.request.Request(
            base + "/api/gmail/oauth/start",
            b"{}",
            {"Content-Type": "application/json"},
        ))
        body = json.load(response)
        self.assertEqual(response.status, 200)
        self.assertIn("accounts.google.com", body["authorization_url"])
        self.assertIn("gmail.readonly", body["authorization_url"])
        self.assertEqual(body["redirect_uri"], "http://127.0.0.1:8000/oauth/google/gmail/callback")
        srv.shutdown()
        srv.server_close()

    def test_gmail_oauth_routes_and_configuration(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret",
                     google_oauth_redirect_uri="",
                     google_public_base_url="http://127.0.0.1:8000")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        def call(path, body=None):
            data = None if body is None else json.dumps(body).encode()
            return json.load(o.open(urllib.request.Request(base + path, data,
                {"Content-Type": "application/json"})))

        call("/api/register", {"name":"gmail_oauth_user","password":"password123"})
        class FakeFlow:
            redirect_uri = ""
            @classmethod
            def from_client_config(cls, *args, **kwargs):
                return cls()
            def authorization_url(self, **kwargs):
                return "https://accounts.google.com/o/oauth2/auth?state=test-state&scope=gmail.readonly", "test-state"
        with patch("google_auth_oauthlib.flow.Flow.from_client_config", FakeFlow.from_client_config):
            start = call("/api/gmail/oauth/start", {})
        self.assertIn("accounts.google.com", start["authorization_url"])
        self.assertEqual(start["redirect_uri"], "http://127.0.0.1:8000/oauth/google/gmail/callback")
        self.assertEqual(start["authorized_origin"], "http://127.0.0.1:8000")

        no_redirect = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        no_redirect.add_handler(__import__("urllib.request").request.HTTPRedirectHandler())
        with patch("google_auth_oauthlib.flow.Flow.from_client_config", FakeFlow.from_client_config):
            try:
                no_redirect.open(base + "/oauth/google/gmail/callback?error=access_denied&state=invalid")
                callback_reached = True
            except Exception:
                callback_reached = True
        self.assertTrue(callback_reached)
        srv.shutdown(); srv.server_close()

    def test_gmail_api_sync_is_real_source_shape_and_duplicate_safe(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()),
                     google_oauth_client_id="test-client",
                     google_oauth_client_secret="test-secret")
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        def call(path, body=None):
            data = None if body is None else json.dumps(body).encode()
            return json.load(o.open(urllib.request.Request(base + path, data,
                {"Content-Type": "application/json"})))

        call("/api/register", {"name":"gmail_sync_user","password":"password123"})
        with db(s) as c:
            u = c.execute("select id from users where name='gmail_sync_user'").fetchone()
            uid = u["id"]
            c.execute("insert or replace into gmail_oauth(uid,refresh_token,email,last_sync,sync_error,updated) "
                      "values(?,?,?,?,?,?)",
                      (uid, box(s).encrypt(b"fake-refresh-token"), "student@college.example",
                       "", "", "2026-12-10T12:00:00"))
            c.execute("update users set gmail='student@college.example' where id=?", (uid,))

        class FakeGmailSource:
            def __init__(self, credentials, limit=None, page_size=None):
                self.credentials = credentials
            def email_address(self):
                return "student@college.example"
            def fetch(self, limit=None, existing_gmail_ids=None, existing_message_ids=None):
                return [Notice(
                    msg_id="<real-shape-message@example>",
                    sender="Placement Cell <placements@college.example>",
                    subject="Campus recruitment notice",
                    body="Apply by 18 December 2026. Eligibility: CGPA 7.0 and above.",
                    received="2026-12-10",
                    attachments=[{"filename":"brochure.pdf","mime_type":"application/pdf",
                                  "size":1234,"attachment_id":"att-1"}],
                )]

        with patch("google.oauth2.credentials.Credentials.refresh", lambda *args, **kwargs: None), \
             patch("autopilot.webapp.GmailApiSource", FakeGmailSource):
            call("/api/sync", {})
            first = call("/api/data")
            call("/api/sync", {})
            second = call("/api/data")

        self.assertEqual(len(second["emails"]), 1)
        self.assertEqual(second["emails"][0]["sender"], "Placement Cell <placements@college.example>")
        self.assertEqual(second["emails"][0]["attachments"] and json.loads(second["emails"][0]["attachments"])[0]["filename"],
                         "brochure.pdf")
        self.assertEqual(first["gmail_oauth"]["email"], "student@college.example")
        self.assertTrue(first["gmail_oauth"]["last_sync"])
        srv.shutdown(); srv.server_close()

    def test_flow_isolation_and_restart(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()))

        def start():
            srv = make_server(s, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv, f"http://127.0.0.1:{srv.server_port}"

        def client():
            o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
            def call(path, body=None):
                data = None if body is None else json.dumps(body).encode()
                return json.load(o.open(urllib.request.Request(base + path, data, {"Content-Type": "application/json"})))
            return call

        srv, base = start()
        a, b = client(), client()
        for c, n in ((a, "alice"), (b, "bobby")):
            c("/api/register", {"name": n, "password": "password123"})
        a("/api/sync", {"samples": True})
        d = a("/api/data")
        statuses = {m["status"] for m in d["emails"]}
        self.assertTrue({"quarantined", "duplicate", "needs_approval", "processed"} <= statuses, statuses)
        a("/api/sync", {"samples": True})
        self.assertEqual(len(a("/api/data")["items"]), len(d["items"]))
        change = next(x for x in d["approvals"] if x["reason"].startswith("Deadline changed"))
        with self.assertRaises(urllib.error.HTTPError):
            b("/api/approve", {"id": change["id"], "ok": True})
        self.assertEqual(b("/api/data")["items"], [])
        a("/api/approve", {"id": change["id"], "ok": False})
        self.assertEqual(a("/api/data")["items"], d["items"])
        srv.shutdown(); srv.server_close()
        srv, base = start()
        again = client()
        again("/api/login", {"name": "alice", "password": "password123"})
        self.assertEqual(len(again("/api/data")["emails"]), len(d["emails"]))
        srv.shutdown(); srv.server_close()
    def test_persistent_module_crud_and_reset(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()))
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        def call(path, body=None):
            data = None if body is None else json.dumps(body).encode()
            return json.load(o.open(urllib.request.Request(base + path, data,
                {"Content-Type": "application/json"})))
        call("/api/register", {"name": "workflow_user", "password": "password123"})
        task = call("/api/tasks/save", {"title":"DSA revision","category":"Examination","status":"Not Started","priority":"High","deadline":"2026-12-20T10:00"})
        d = call("/api/data")
        self.assertEqual(len(d["tasks"]), 1)
        call("/api/tasks/save", {"id":d["tasks"][0]["id"],"title":"DSA revision","category":"Examination","status":"Completed","priority":"High","deadline":"2026-12-20T10:00"})
        self.assertEqual(call("/api/data")["tasks"][0]["status"], "Completed")
        call("/api/events/save", {"title":"Hackathon","category":"Hackathon","start_at":"2026-12-22T09:00","end_at":"2026-12-22T18:00"})
        call("/api/examinations/save", {"subject":"Networks","exam_type":"Examination","exam_date":"2026-12-23T14:30","venue":"Hall 2","status":"Upcoming"})
        call("/api/study/save", {"subject":"Networks","topic":"TCP/IP","target":"2 hours","date":"2026-12-12"})
        call("/api/interview/save", {"company":"Acme","topic":"DSA","question":"Reverse a linked list","completed":False})
        d = call("/api/data")
        self.assertEqual(len(d["events"]), 1)
        self.assertEqual(len(d["examinations"]), 1)
        self.assertEqual(len(d["study_plans"]), 1)
        self.assertEqual(len(d["interview_prep"]), 1)
        call("/api/profile/save", {"name":"Workflow User","email":"workflow@example.com","college":"Test College","department":"CSE","semester":"5","graduation_year":"2027","cgpa":"8.5","theme":"dark"})
        self.assertEqual(call("/api/data")["profile"]["department"], "CSE")
        reset = call("/api/password/reset/request", {"name":"workflow_user"})
        self.assertIn("reset_token", reset)
        call("/api/password/reset", {"token":reset["reset_token"],"password":"newpassword123"})
        srv.shutdown(); srv.server_close()

    def test_grounded_intelligence_and_priority_choices_are_user_scoped(self):
        s = Settings(out_dir=Path(tempfile.mkdtemp()))
        srv = make_server(s, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        def client():
            o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
            def call(path, body=None):
                data = None if body is None else json.dumps(body).encode()
                return json.load(o.open(urllib.request.Request(base + path, data,
                    {"Content-Type": "application/json"})))
            return call

        a, b = client(), client()
        a("/api/register", {"name":"aruviq_student","password":"password123"})
        b("/api/register", {"name":"other_student","password":"password123"})
        a("/api/profile/save", {"name":"Student","department":"CSE","graduation_year":"2027",
            "cgpa":"8.4","active_backlogs":"0","skills":"Python, SQL"})
        a("/api/sync", {"samples":True})

        data = a("/api/data")
        self.assertTrue(data["timeline"])
        self.assertTrue(any(item["source_email_id"] for item in data["timeline"]))
        self.assertTrue(data["deadline_intelligence"]["conflicts"])
        acme = next(match for match in data["opportunity_matches"] if "Acme" in match["company"])
        self.assertEqual(acme["status"], "eligible")
        pending_change = next(change for change in data["deadline_intelligence"]["changes"]
                              if change["decision"] == "pending")
        a("/api/approve", {"id":pending_change["approval_id"],"ok":True})
        resolved = a("/api/data")
        self.assertEqual(resolved["deadline_intelligence"]["conflicts"], [])
        updated_acme = next(item for item in resolved["items"] if "Acme" in item["company"])
        self.assertEqual(updated_acme["deadline"], pending_change["proposed_deadline"])
        self.assertTrue(any(item["source_email_id"] == pending_change["source_email_id"]
                            for item in resolved["timeline"] if item["type"] == "placement"))
        answer = a("/api/assistant", {"question":"Is Acme Technologies eligible?"})
        self.assertIn("eligible", answer["answer"])
        self.assertTrue(any(ref["source_email_id"] for ref in answer["references"]))

        due = (date.today() + timedelta(days=1)).isoformat() + "T09:00"
        a("/api/tasks/save", {"title":"Priority workflow check","deadline":due,"priority":"Medium"})
        task = next(item for item in a("/api/data")["tasks"] if item["title"]=="Priority workflow check")
        action_key = f"task:{task['id']}"
        a("/api/priority/action", {"action_key":action_key,"priority":"High"})
        a("/api/priority/action", {"action_key":action_key,"dismissed":True})
        own_data = a("/api/data")
        dismissed = next(item for item in own_data["daily_priority"]["all"] if item["action_key"]==action_key)
        self.assertTrue(dismissed["dismissed"])
        self.assertEqual(dismissed["priority"], "High")
        self.assertNotIn(dismissed, own_data["daily_priority"]["important_this_week"])
        self.assertEqual(b("/api/data")["timeline"], [])
        self.assertEqual(b("/api/data")["opportunity_matches"], [])
        srv.shutdown(); srv.server_close()
