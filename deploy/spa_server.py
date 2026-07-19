#!/usr/bin/env python3
"""Minimal SPA static server for a Vite `dist/` (stdlib only, no deps).

Why this exists in the repo: the library SPA used to be served by a throwaway script that lived in a
scratch directory. The script was deleted with the scratch dir, the port went quiet, and
`library.bugvector.uz` served 502 — taking the bot's `/auth` login flow and `/admin` with it. Anything the
deployment depends on has to be versioned.

SPA fallback: a client-side router owns `/auth`, `/admin`, `/login`, so any path that is not a real file
must return `index.html` (otherwise a refresh or a deep link 404s). Real files keep their own content type.

Bound to loopback: the Cloudflare tunnel is the only public path in.

Usage:  spa_server.py <dist-dir> [--port 8790] [--host 127.0.0.1]
"""

from __future__ import annotations

import argparse
import os
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class SPAHandler(SimpleHTTPRequestHandler):
    """Static files, with unknown paths falling back to index.html."""

    # Hashed Vite assets are immutable; index.html must never be cached or a deploy looks like a no-op.
    _IMMUTABLE_PREFIX = "/assets/"

    def send_head(self):  # noqa: D102 — SimpleHTTPRequestHandler override
        path = self.translate_path(self.path)
        # translate_path already normalises and confines to the serving root; only fall back when the
        # requested path is genuinely absent (a directory without index.html counts as absent too).
        if not os.path.exists(path) or (
            os.path.isdir(path) and not os.path.exists(os.path.join(path, "index.html"))
        ):
            self.path = "/index.html"
        return super().send_head()

    def end_headers(self):  # noqa: D102
        if self.path.startswith(self._IMMUTABLE_PREFIX):
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        else:
            self.send_header("Cache-Control", "no-cache")
        # Static SPA: no reason to allow framing or content sniffing.
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        # journald already timestamps; keep one compact line per request.
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="path to the built dist/ directory")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    root = Path(args.directory).resolve()
    index = root / "index.html"
    if not index.is_file():
        # Fail loudly at startup rather than serving 404s forever — systemd will surface this.
        print(f"error: {index} not found — build the SPA first", file=sys.stderr)
        return 2

    handler = partial(SPAHandler, directory=str(root))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(
        f"serving {root} on http://{args.host}:{args.port} (SPA fallback → index.html)",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
