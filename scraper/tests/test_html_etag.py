"""The app shell is revalidated, not re-sent: an unchanged page answers 304 to its own
ETag (including Cloudflare's weakened W/ form), and admin pages are never cached."""
import io
import os
import sys
import unittest
from email.message import Message

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402


def serve(path="/", if_none_match=None, html="<html>" + "x" * 2000 + "</html>"):
    h = object.__new__(dashboard.DashboardHandler)
    h.wfile, h.path, h.command = io.BytesIO(), path, "GET"
    h.request_version, h.requestline, h.client_address = "HTTP/1.1", f"GET {path} HTTP/1.1", ("127.0.0.1", 0)
    h.headers = Message()
    h.headers["Accept-Encoding"] = "identity"
    if if_none_match:
        h.headers["If-None-Match"] = if_none_match
    h.log_message = lambda *a, **k: None
    h.send_html(html)
    raw = h.wfile.getvalue().decode("latin-1")
    head = raw.split("\r\n\r\n", 1)[0]
    return int(head.split()[1]), {k.lower(): v for k, v in
                                   (l.split(": ", 1) for l in head.split("\r\n")[1:])}


class HtmlRevalidation(unittest.TestCase):
    def test_send_error_json_exists(self):
        """Six handlers call it; it was missing, so each of their error paths was a 502."""
        self.assertTrue(callable(getattr(dashboard.DashboardHandler, "send_error_json", None)))

    def test_unchanged_page_answers_304_to_its_etag(self):
        status, headers = serve()
        self.assertEqual(status, 200)
        self.assertEqual(headers["cache-control"], "no-cache, no-transform")       # else Cloudflare drops the tag
        tag = headers["etag"]
        # Weak, or Cloudflare strips it from the compressed response.
        self.assertTrue(tag.startswith('W/"'), tag)
        self.assertEqual(serve(if_none_match=tag)[0], 304)
        self.assertEqual(serve(if_none_match=tag.removeprefix("W/"))[0], 304)

    def test_a_changed_page_is_sent_again(self):
        _, headers = serve(html="<html>old" + "x" * 2000 + "</html>")
        self.assertEqual(serve(if_none_match=headers["etag"])[0], 200)

    def test_admin_pages_are_never_stored(self):
        status, headers = serve(path="/admin")
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["cache-control"])
        self.assertNotIn("etag", headers)


class AppScriptIsExternal(unittest.TestCase):
    def test_big_inline_script_becomes_an_immutable_file(self):
        body = "var x = 1;" + " " * 60000
        html = dashboard._externalize_app_script(f"<html><script>{body}</script><script>tiny()</script></html>")
        name = dashboard._APP_JS["current"]
        self.assertIn(f'<script src="/static/{name}"></script>', html)
        self.assertIn("<script>tiny()</script>", html)
        self.assertEqual(dashboard._APP_JS[name][0], body.encode())

    def test_small_pages_are_left_alone(self):
        html = "<html><script>tiny()</script></html>"
        self.assertEqual(dashboard._externalize_app_script(html), html)

    def test_the_real_shell_externalizes_and_still_parses_as_one_script(self):
        html = dashboard._externalize_app_script(dashboard._strip_style_comments(
            dashboard.DASHBOARD_HTML_FILE.read_text(encoding="utf-8")))
        self.assertLess(len(html), 300_000)
        self.assertIn('<script src="/static/app.', html)

    def test_developer_notes_leave_the_markup_but_markers_and_scripts_stay(self):
        src = ('<p>a</p><!-- a long note\nabout > things --><!--film-->'
               '<script>var x = "<!-- in a string -->";</script><!-- another note --><b>b</b>')
        self.assertEqual(dashboard._strip_html_comments(src),
                         '<p>a</p><!--film--><script>var x = "<!-- in a string -->";</script><b>b</b>')

    def test_css_comment_stripping_is_safe(self):
        import re
        tpl = dashboard.DASHBOARD_HTML_FILE.read_text(encoding="utf-8")
        for block in re.findall(r"<style[^>]*>(.*?)</style>", tpl, re.S):
            # a quoted string holding "/*" would be cut by the comment regex
            self.assertIsNone(re.search(r"[\"'][^\"'\n]*/\*", block))
        out = dashboard._strip_style_comments("<style>a{x:1}/* note */b{y:2}</style><p>/* kept */</p>")
        self.assertEqual(out, "<style>a{x:1}b{y:2}</style><p>/* kept */</p>")


if __name__ == "__main__":
    unittest.main()
