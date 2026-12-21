# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import argparse
import functools
import http.server
import os
import sys
from pathlib import Path

import httpx

from . import __version__
from .discover import discover
from .http import DEFAULT_UA, Blocked, PoliteClient
from .poll import poll_all
from .recipe import load_recipes, save_recipe


def _dirs(a):
    env = os.environ.get
    return (Path(a.recipes or env("SITEFEED_RECIPES", "recipes")),
            Path(a.state or env("SITEFEED_STATE", "state")),
            Path(a.out or env("SITEFEED_OUT", "out")))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="sitefeed", description="Build Atom feeds for sites that have none, politely.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--recipes"), p.add_argument("--state"), p.add_argument("--out")
    p.add_argument("--user-agent", default=os.environ.get("SITEFEED_UA", DEFAULT_UA))
    p.add_argument("--request-delay", type=float, default=2.0, help="seconds between requests to one host")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover", help="find the best method for a site and save a recipe")
    d.add_argument("url"), d.add_argument("--name"), d.add_argument("--no-browser", action="store_true")
    po = sub.add_parser("poll", help="poll due recipes and write Atom files")
    po.add_argument("--force", action="store_true"), po.add_argument("--only")
    po.add_argument("--base-url", default=os.environ.get("SITEFEED_BASE_URL", "http://127.0.0.1:8765"))
    s = sub.add_parser("serve", help="serve the Atom files over HTTP")
    s.add_argument("--host", default="127.0.0.1"), s.add_argument("--port", type=int, default=8765)
    sub.add_parser("list", help="list saved recipes")
    a = p.parse_args(argv)
    recipes_dir, state_dir, out_dir = _dirs(a)

    if a.cmd == "list":
        for r in load_recipes(recipes_dir):
            print(f"{r['slug']:40} {r['method']:9} {r['url']}")
        return 0
    if a.cmd == "serve":
        out_dir.mkdir(parents=True, exist_ok=True)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out_dir))
        srv = http.server.ThreadingHTTPServer((a.host, a.port), handler)
        print(f"serving {out_dir} on http://{a.host}:{a.port}/", file=sys.stderr)
        srv.serve_forever()
        return 0

    client = PoliteClient(user_agent=a.user_agent, request_delay=a.request_delay)
    try:
        if a.cmd == "discover":
            try:
                recipe = discover(a.url, client, a.name, use_browser=not a.no_browser)
            except Blocked as e:
                print(f"REFUSED: {e.reason} ({e.url}). Skipping this site.", file=sys.stderr)
                return 2
            except LookupError as e:
                print(f"NOTHING FOUND: {e}", file=sys.stderr)
                return 3
            except httpx.HTTPError as e:
                print(f"NETWORK ERROR: {e}", file=sys.stderr)
                return 4
            path = save_recipe(recipe, recipes_dir)
            print(f"method: {recipe['method']}\nrecipe: {path}")
            return 0
        if a.cmd == "poll":
            for slug, status in poll_all(load_recipes(recipes_dir), client, state_dir, out_dir,
                                         force=a.force, only=a.only, base_url=a.base_url.rstrip("/")):
                print(f"{slug}: {status}")
            return 0
    finally:
        client.close()
    return 1


if __name__ == "__main__":
    sys.exit(main())
