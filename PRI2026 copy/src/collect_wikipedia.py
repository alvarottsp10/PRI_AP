"""Collect the English Wikipedia articles of the linked games.

Input:  data/raw/wikidata_games.jsonl (enwiki_title of each item)
Output: data/raw/wikipedia_pages.jsonl (latest revision wikitext per article)

Uses the MediaWiki Action API with 50 titles per request. The output is
appended to, so an interrupted run can be resumed by running it again.
"""

import json
import os

from common import (
    WIKIDATA_RAW, WIKIPEDIA_RAW, chunks, get_json, make_session, read_jsonl,
)


API_URL = "https://en.wikipedia.org/w/api.php"


def already_collected():
    if not os.path.exists(WIKIPEDIA_RAW):
        return set()
    return {page["requested_title"] for page in read_jsonl(WIKIPEDIA_RAW)}


def fetch_batch(session, titles):
    """Return {requested_title: page} for one batch, following continuations."""
    params = {
        "action": "query",
        "prop": "revisions",
        "rvprop": "ids|timestamp|content",
        "rvslots": "main",
        "titles": "|".join(titles),
        "redirects": 1,
        "format": "json",
        "formatversion": 2,
        "maxlag": 5,
    }

    # requested title -> final title (after normalization and redirects)
    resolved = {title: title for title in titles}
    pages = {}

    while True:
        payload = get_json(session, API_URL, params=params)
        query = payload.get("query", {})

        for step in ("normalized", "redirects"):
            for entry in query.get(step, []):
                for requested, current in resolved.items():
                    if current == entry["from"]:
                        resolved[requested] = entry["to"]

        for page in query.get("pages", []):
            if page.get("missing") or not page.get("revisions"):
                continue
            revision = page["revisions"][0]
            pages[page["title"]] = {
                "title": page["title"],
                "pageid": page["pageid"],
                "revid": revision["revid"],
                "timestamp": revision["timestamp"],
                "wikitext": revision["slots"]["main"]["content"],
            }

        if "continue" not in payload:
            break
        params.update(payload["continue"])

    result = {}
    for requested, final in resolved.items():
        if final in pages:
            result[requested] = dict(pages[final], requested_title=requested)
    return result


def main():
    titles = sorted({
        item["enwiki_title"]
        for item in read_jsonl(WIKIDATA_RAW)
        if item.get("enwiki_title")
    })
    done = already_collected()
    pending = [title for title in titles if title not in done]

    print(f"Articles linked: {len(titles):,}")
    print(f"Already collected: {len(done):,}")
    print(f"To collect: {len(pending):,}")

    session = make_session()
    os.makedirs(os.path.dirname(WIKIPEDIA_RAW), exist_ok=True)

    collected = 0
    missing = 0
    batches = list(chunks(pending, 50))

    with open(WIKIPEDIA_RAW, "a", encoding="utf-8") as output:
        for number, batch in enumerate(batches, start=1):
            pages = fetch_batch(session, batch)
            for title in batch:
                if title in pages:
                    output.write(json.dumps(pages[title], ensure_ascii=False) + "\n")
                    collected += 1
                else:
                    missing += 1
            output.flush()
            if number % 10 == 0 or number == len(batches):
                print(f"  {number}/{len(batches)} requests")

    print("\n=== WIKIPEDIA COLLECTION COMPLETE ===")
    print(f"Collected now: {collected:,}")
    print(f"Not found: {missing:,}")
    print(f"Output: {WIKIPEDIA_RAW}")


if __name__ == "__main__":
    main()
