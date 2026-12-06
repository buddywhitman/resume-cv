"""Pure-function tests for the cookieless blog_view classification in analytics.py."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analytics  # noqa: E402


class ClassifyUserAgentTest(unittest.TestCase):
    def test_ai_agents(self):
        self.assertEqual(analytics.classify_user_agent(
            "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2; +https://openai.com/gptbot)"),
            ("gptbot", "ai_crawler"))
        self.assertEqual(analytics.classify_user_agent(
            "Mozilla/5.0 (compatible; ChatGPT-User/1.0; +https://openai.com/bot)"), ("chatgpt-user", "ai_assistant"))
        self.assertEqual(analytics.classify_user_agent("PerplexityBot/1.0"), ("perplexitybot", "ai_search"))
        self.assertEqual(analytics.classify_user_agent("ClaudeBot/1.0; +claudebot@anthropic.com"),
                         ("claudebot", "ai_crawler"))

    def test_search_crawlers_and_browsers(self):
        self.assertEqual(analytics.classify_user_agent(
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"), ("googlebot", "search_crawler"))
        self.assertEqual(analytics.classify_user_agent(
            "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36"),
            ("browser", "browser"))
        self.assertEqual(analytics.classify_user_agent("python-requests/2.31"), ("other_bot", "other_bot"))
        self.assertEqual(analytics.classify_user_agent(""), ("unknown", "unknown"))
        self.assertEqual(analytics.classify_user_agent(None), ("unknown", "unknown"))


class ClassifyReferrerTest(unittest.TestCase):
    def test_sources(self):
        self.assertEqual(analytics.classify_referrer("https://chatgpt.com/"), ("chatgpt.com", "chatgpt"))
        self.assertEqual(analytics.classify_referrer("https://www.perplexity.ai/search?q=x"),
                         ("www.perplexity.ai", "perplexity"))
        self.assertEqual(analytics.classify_referrer("https://www.google.co.in/"), ("www.google.co.in", "google"))
        self.assertEqual(analytics.classify_referrer("https://jobs.guaqai.me/blogs"), ("jobs.guaqai.me", "internal"))
        self.assertEqual(analytics.classify_referrer("https://example.org/a"), ("example.org", "other"))

    def test_path_is_dropped_and_empty_is_direct(self):
        host, _ = analytics.classify_referrer("https://www.google.com/search?q=private+query")
        self.assertNotIn("search", host)
        self.assertEqual(analytics.classify_referrer(""), ("", "direct"))
        self.assertEqual(analytics.classify_referrer(None), ("", "direct"))
        self.assertEqual(analytics.classify_referrer("not a url"), ("", "direct"))


class TrackBlogViewTest(unittest.TestCase):
    """Runs dashboard._track_blog_view's source against a fake analytics module, so the
    test needs no database (importing dashboard.py would initialise one)."""

    def _load(self, fake):
        import ast
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard.py")).read()
        fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_track_blog_view")
        ns = {"analytics": fake}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), "dashboard.py", "exec"), ns)
        return ns["_track_blog_view"]

    def test_records_one_cookieless_event(self):
        calls = []

        class Fake:
            classify_user_agent = staticmethod(analytics.classify_user_agent)
            classify_referrer = staticmethod(analytics.classify_referrer)

            @staticmethod
            def capture(event, distinct_id, **props):
                calls.append((event, distinct_id, props))

        class Handler:
            path = "/blogs/some-post?utm_source=linkedin"
            headers = {"User-Agent": "Mozilla/5.0 (compatible; GPTBot/1.2)", "Referer": "https://chatgpt.com/c/123"}

        self._load(Fake)(Handler(), "post", "some-post")
        self.assertEqual(len(calls), 1)
        event, did, props = calls[0]
        self.assertEqual((event, did), ("blog_view", "blog-anonymous"))
        self.assertEqual(props["agent_type"], "ai_crawler")
        self.assertEqual(props["referrer_source"], "chatgpt")
        self.assertEqual(props["referrer_host"], "chatgpt.com")
        self.assertEqual(props["utm_source"], "linkedin")
        self.assertIs(props["$process_person_profile"], False)

    def test_never_raises(self):
        class Broken:
            @staticmethod
            def classify_user_agent(ua):
                raise RuntimeError("boom")

        class Handler:
            path = "/blogs"
            headers = {}

        self._load(Broken)(Handler(), "hub")  # must not raise


if __name__ == "__main__":
    unittest.main()
