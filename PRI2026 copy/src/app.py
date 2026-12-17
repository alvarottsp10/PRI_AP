"""Web interface of GameFinder: one search box, the five methods and the filters.

  python src/app.py              # then open http://localhost:8000

Needs Solr running (make solr-start) and the semantic index (make m3-index).
For the dense, passages and hybrid methods each result shows the passage of
its description that is closest to the query.
"""

import argparse
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from common import LINKED, read_jsonl
from search_m3 import INDEX, SemanticSearch, query

METHODS = {
    "hybrid_dense": "Final: hybrid (simple + dense)",
    "hybrid": "Hybrid (simple + passages)",
    "tuned": "Tuned hybrid (boosted, name 1 + passages)",
    "passages": "Semantic, passages",
    "dense": "Semantic, one vector",
    "simple": "Lexical, simple",
    "boosted": "Lexical, boosted",
}

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>GameFinder</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body {{ font-family: -apple-system, 'Segoe UI', sans-serif; margin: 0; background: #f4f6fa; color: #1b2540; }}
 header {{ background: #1b2540; color: #fff; padding: 22px 48px; }}
 header h1 {{ margin: 0; font-size: 28px; }} header p {{ margin: 4px 0 0; color: #c9d2e3; }}
 form {{ padding: 22px 48px 6px; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }}
 input[type=text] {{ flex: 1 1 420px; font-size: 18px; padding: 10px 14px; border: 1px solid #cfd6e2; border-radius: 8px; }}
 select, button {{ font-size: 16px; padding: 9px 12px; border-radius: 8px; border: 1px solid #cfd6e2; background: #fff; }}
 button {{ background: #2a78d6; color: #fff; border: none; }}
 label {{ font-size: 15px; }}
 .meta {{ padding: 0 48px; color: #6b7689; font-size: 14px; }}
 ol {{ padding: 6px 48px 40px 78px; }}
 li {{ background: #fff; border: 1px solid #e3e7ee; border-radius: 10px; padding: 14px 18px; margin-bottom: 10px; }}
 .name {{ font-size: 18px; font-weight: 700; }} .name a {{ color: #1b2540; text-decoration: none; }}
 .info {{ color: #6b7689; font-size: 13px; margin-top: 3px; }}
 .tag {{ display: inline-block; background: #dbe6f4; color: #2a78d6; border-radius: 5px; padding: 1px 7px; margin: 4px 4px 0 0; font-size: 12px; }}
 .passage {{ margin-top: 8px; font-size: 14px; color: #4a5568; border-left: 3px solid #2a9d6f; padding-left: 10px; }}
</style></head><body>
<header><h1>GameFinder</h1><p>Find Steam games by the experience you describe</p></header>
<form method="get">
 <input type="text" name="q" value="{q}" placeholder="e.g. relaxing farming game without combat" autofocus>
 <select name="method">{methods}</select>
 <label><input type="checkbox" name="linux" {linux}> Linux</label>
 <label>min. reviews <select name="reviews">{reviews}</select></label>
 <label>min. positive <select name="positive">{positive}</select></label>
 <button>Search</button>
</form>
{results}
</body></html>"""


class App:
    def __init__(self, index):
        self.engine = SemanticSearch(index)
        self.games = {str(game["appid"]): game for game in read_jsonl(LINKED)}

    def page(self, params):
        q = params.get("q", [""])[0].strip()
        method = params.get("method", ["hybrid_dense"])[0]
        method = method if method in METHODS else "hybrid_dense"
        linux = "linux" in params
        reviews = params.get("reviews", ["0"])[0]
        positive = params.get("positive", ["0"])[0]
        filters = (["linux:true"] if linux else []) + \
            ([f"total_reviews:[{int(reviews)} TO *]"] if reviews != "0" else []) + \
            ([f"positive_ratio:[{float(positive)} TO *]"] if positive != "0" else [])
        results = self.results(q, method, filters) if q else ""

        def options(values, current):
            return "".join(f'<option value="{value}"{" selected" if value == current else ""}>{label}</option>'
                           for value, label in values)
        return PAGE.format(
            q=html.escape(q), linux="checked" if linux else "", results=results,
            methods=options(METHODS.items(), method),
            reviews=options([("0", "any"), ("100", "100"), ("1000", "1,000")], reviews),
            positive=options([("0", "any"), ("0.7", "70%"), ("0.85", "85%")], positive))

    def results(self, q, method, filters):
        docs, candidates = query(self.engine, method, q, filters)
        items = []
        for doc in docs:
            game = self.games.get(str(doc["id"]), {})
            tags = "".join(f'<span class="tag">{html.escape(tag)}</span>'
                           for tag in list(game.get("tags") or {})[:6])
            ratio = game.get("positive_ratio")
            info = " · ".join(part for part in (
                ", ".join(game.get("genres") or []),
                f"{game.get('total_reviews') or 0:,} reviews",
                f"{ratio:.0%} positive" if ratio is not None else "",
                "Linux" if game.get("linux") else "") if part)
            passage = ""
            if method in ("dense", "passages", "hybrid", "tuned", "hybrid_dense"):
                text, score = self.engine.best_passage(q, game)
                passage = f'<div class="passage">{html.escape(text[:420])}{"…" if len(text) > 420 else ""}</div>'
            items.append(
                f'<li><div class="name"><a href="https://store.steampowered.com/app/{doc["id"]}" '
                f'target="_blank">{html.escape(doc["name"] or "")}</a></div>'
                f'<div class="info">{html.escape(info)}</div>{tags}{passage}</li>')
        return (f'<div class="meta">{METHODS[method]} · {candidates:,} games after filters</div>'
                f'<ol>{"".join(items)}</ol>')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--index", default=INDEX)
    args = parser.parse_args()
    app = App(args.index)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path != "/":
                self.send_error(404)
                return
            body = app.page(parse_qs(url.query)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    print(f"GameFinder on http://localhost:{args.port}", flush=True)
    ThreadingHTTPServer(("localhost", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
