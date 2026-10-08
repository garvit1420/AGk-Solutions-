"""Security headers for the React app shell.

Imported by the settings module, so this file must not import Django.
"""

# Scripts may only come from this server: no inline scripts, no eval, no
# third-party hosts. With session-cookie auth, XSS is the main remaining way to
# act as a logged-in user, and this stops injected <script> tags from running.
# Inline styles stay allowed because UI components set them at runtime, and
# they cannot execute code.
CONTENT_SECURITY_POLICY = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


def add_frontend_headers(headers, path, url):
    """WhiteNoise hook. Gives a directly requested /index.html the same
    headers as the shell served by :func:`apps.core.views.spa`."""
    if url.endswith(".html"):
        headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        headers["Cache-Control"] = "no-cache"
