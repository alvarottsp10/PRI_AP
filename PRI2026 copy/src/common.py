"""Shared paths and helpers for the data pipeline."""

import json
import os
import time

import requests


RAW_DIR = "data/raw"
PROCESSED_DIR = "data/processed"

STEAM_RAW = f"{RAW_DIR}/games.json"
STEAM_CLEAN = f"{PROCESSED_DIR}/games_clean.jsonl"

WIKIDATA_RAW = f"{RAW_DIR}/wikidata_games.jsonl"
WIKIPEDIA_RAW = f"{RAW_DIR}/wikipedia_pages.jsonl"
WIKIPEDIA_CLEAN = f"{PROCESSED_DIR}/wikipedia_clean.jsonl"

LINKED = f"{PROCESSED_DIR}/games_linked.jsonl"
LINK_STATS = f"{PROCESSED_DIR}/link_stats.json"
PROCESSING_STATS = f"{PROCESSED_DIR}/processing_stats.json"
COLLECTION_STATS = f"{PROCESSED_DIR}/collection_stats.json"

FIGURES_DIR = "report/figures"
REPORT_STATS_TEX = "report/stats.tex"

# Wikimedia APIs require a descriptive User-Agent with contact information.
# https://meta.wikimedia.org/wiki/User-Agent_policy
USER_AGENT = (
    "GameFinder-PRI-FEUP/1.0 "
    "(academic project, FEUP U.Porto; up202207733@up.pt) "
    "python-requests"
)


def make_session():
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def get_json(session, url, params=None, retries=8, method="GET", data=None):
    """Request with backoff on 429/5xx, timeouts and Wikimedia maxlag.

    maxlag waits (server busy) do not count as failed attempts; they are
    retried for up to MAX_LAG_WAITS times with a growing delay.
    """
    delay = 5
    lag_waits = 0
    attempt = 0

    while attempt < retries:
        try:
            if method == "POST":
                response = session.post(url, data=data, params=params, timeout=300)
            else:
                response = session.get(url, params=params, timeout=300)

            if response.status_code in (429, 500, 502, 503, 504):
                wait = _retry_after(response, delay)
                print(f"  HTTP {response.status_code}, retrying in {wait}s")
                time.sleep(wait)
                delay = min(delay * 2, 300)
                attempt += 1
                continue

            response.raise_for_status()
            payload = response.json()

            error = payload.get("error") if isinstance(payload, dict) else None
            if error and error.get("code") == "maxlag":
                lag_waits += 1
                if lag_waits > MAX_LAG_WAITS:
                    raise RuntimeError("Server lag too high for too long, try again later")
                wait = max(_retry_after(response, 5), min(5 * lag_waits, 60))
                print(f"  server busy (maxlag), waiting {wait}s")
                time.sleep(wait)
                continue

            return payload

        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError, ValueError) as exc:
            # ValueError: the server cut the response and the JSON is incomplete
            print(f"  {type(exc).__name__}, retrying in {delay}s")
            time.sleep(delay)
            delay = min(delay * 2, 300)
            attempt += 1

    raise RuntimeError(f"Failed after {retries} attempts: {url}")


MAX_LAG_WAITS = 60


def _retry_after(response, default):
    try:
        return max(int(response.headers.get("Retry-After", default)), 1)
    except ValueError:
        return default


def read_jsonl(path):
    with open(path, "r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if line:
                yield json.loads(line)


def write_jsonl(path, records):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    count = 0
    with open(path, "w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]