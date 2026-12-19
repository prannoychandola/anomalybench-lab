"""Bounded, read-only WSGI interface for the public benchmark demo."""
from __future__ import annotations

import json
from urllib.parse import parse_qs

from .dashboard import Dashboard, ROOT, STATIC, UnknownSeries, public_report


def create_app(state=None):
    state = state if state is not None else Dashboard(cache_size=4)

    def application(environ, start_response):
        path = environ.get("PATH_INFO", "/")
        method = environ.get("REQUEST_METHOD", "GET")
        def respond(status, content, kind="application/json", extra=()):
            body = content if isinstance(content, bytes) else json.dumps(content, allow_nan=False).encode()
            start_response(status, [
                ("Content-Type", kind + "; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "no-referrer"),
                ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"),
                *extra,
            ])
            return [] if method == "HEAD" else [body]

        if method not in ("GET", "HEAD"):
            return respond("405 Method Not Allowed", {"error": "Read-only API."}, extra=[("Allow", "GET, HEAD")])
        if path in STATIC:
            filename, kind = STATIC[path]
            return respond("200 OK", (ROOT / "web" / filename).read_bytes(), kind)
        if path not in ("/api/health", "/api/report", "/api/series"):
            return respond("404 Not Found", {"error": "Not found."})
        # The report and scoring cache are shared by bounded server threads.
        with state.lock:
            try:
                report = state.get_report()
            except (OSError, ValueError, KeyError, TypeError):
                state.report = None
                state.report_revision = None
                state.cache.clear()
                return respond("503 Service Unavailable", {"error": "Benchmark report unavailable."})
            if path == "/api/health":
                return respond("200 OK", {"status": "ready", "mode": "live-python", "series": len(report["series"])})
            if path == "/api/report":
                return respond("200 OK", public_report(report))
            try:
                files = parse_qs(environ.get("QUERY_STRING", ""), max_num_fields=4).get("file", [])
                if len(files) != 1:
                    raise UnknownSeries("Expected one series.")
                return respond("200 OK", state.series(files[0], report))
            except (UnknownSeries, ValueError):
                return respond("404 Not Found", {"error": "Unknown or invalid benchmark series."})
            except (OSError, TypeError, KeyError):
                return respond("500 Internal Server Error", {"error": "Could not load benchmark series."})
    return application
