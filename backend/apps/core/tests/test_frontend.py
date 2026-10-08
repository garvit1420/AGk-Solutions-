"""Serving the built React app from Django."""

import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

APP_HTML = '<!doctype html><title>App</title><div id="root"></div>'


class FrontendServingTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dist = Path(cls._tmp.name)
        (cls.dist / "index.html").write_text(APP_HTML, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()
        super().tearDownClass()

    def get(self, path, dist=None):
        with override_settings(FRONTEND_DIST=dist or self.dist):
            return self.client.get(path)

    def test_root_serves_the_app(self):
        response = self.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<div id="root">')

    def test_app_routes_serve_the_app(self):
        # Reloading the browser on /students must not 404.
        for path in ("/login", "/students", "/students/42/edit"):
            with self.subTest(path=path):
                self.assertContains(self.get(path), '<div id="root">')

    def test_app_shell_is_revalidated_and_locked_down(self):
        response = self.get("/")
        self.assertEqual(response["Cache-Control"], "no-cache")
        self.assertIn("script-src 'self'", response["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertEqual(response["X-Frame-Options"], "DENY")

    def test_mistyped_api_urls_are_real_404s(self):
        response = self.get("/api/does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b'<div id="root">', response.content)

    def test_admin_is_still_served_by_django(self):
        response = self.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_missing_build_explains_what_to_run(self):
        with tempfile.TemporaryDirectory() as empty:
            response = self.get("/", dist=Path(empty))
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "npm run build", status_code=503)

    def test_only_read_methods_are_accepted(self):
        with override_settings(FRONTEND_DIST=self.dist):
            response = self.client.post("/students")
        self.assertEqual(response.status_code, 405)
