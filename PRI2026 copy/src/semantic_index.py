"""Build the full-collection MiniLM index for Milestone 3."""

import argparse
import hashlib
import json
from itertools import count, islice
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

from common import LINKED, read_jsonl

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
INDEX = Path("data/processed/semantic.npz")


CHUNK_TOKENS = 160
CHUNK_OVERLAP = 32


def document_text(game):
    description = game.get("description") or game.get("short_description")
    return ". ".join(part for part in (game.get("name"), description) if part)


def passages(game, tokenizer):
    """Keep the title and split the description into overlapping token windows."""
    title = game.get("name")
    description = game.get("description") or game.get("short_description") or ""
    if title:
        yield title
    offsets = tokenizer(description, add_special_tokens=False, truncation=False,
                        return_offsets_mapping=True, verbose=False)["offset_mapping"]
    for start in range(0, len(offsets), CHUNK_TOKENS - CHUNK_OVERLAP):
        end = min(start + CHUNK_TOKENS, len(offsets))
        yield description[offsets[start][0]:offsets[end - 1][1]]
        if end == len(offsets):
            break
    if not title and not offsets:
        yield ""


def load_model(model_name, device=None, revision=None):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name, device=device, revision=revision)


CHECKPOINT_GAMES = 512


def save_arrays(path, **arrays):
    """Publish a complete file so an interrupted write can be retried."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            np.savez(file, **arrays)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def encode_batch(games, model, batch_size):
    texts, counts = [], []
    for game in games:
        snippets = list(passages(game, model.tokenizer))
        texts.extend(snippets)
        counts.append(len(snippets))
    options = dict(batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)
    return {
        "single": model.encode([document_text(game) for game in games], **options),
        "chunks": model.encode(texts, **options),
        "counts": np.array(counts),
    }


def build_index(source, output, model, model_name, batch_size, limit=None, revision=None):
    with source.open("rb") as file:
        checksum = hashlib.file_digest(file, "sha256").hexdigest()
    manifest = {
        "model": model_name,
        "revision": revision,
        "source_sha256": checksum,
        "sample": limit is not None,
        "chunk_tokens": CHUNK_TOKENS,
        "chunk_overlap": CHUNK_OVERLAP,
        "chunk_scoring": "max",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    checkpoints = None
    if model_name == MODEL_NAME and revision == MODEL_REVISION:
        settings = {**manifest, "limit": limit, "batch_size": batch_size,
                    "checkpoint_games": CHECKPOINT_GAMES}
        key = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:20]
        checkpoints = output.parent / f"{output.name}.checkpoints" / key
        checkpoints.mkdir(parents=True, exist_ok=True)

    documents, seen = [], set()
    single, chunks, counts = [], [], []
    games = islice(read_jsonl(source), limit)
    for part in count(1):
        batch = list(islice(games, CHECKPOINT_GAMES))
        if not batch:
            break
        for game in batch:
            appid = str(game["appid"])
            if appid in seen:
                raise ValueError(f"Duplicate appid {appid} in {source}")
            seen.add(appid)
            documents.append({
                "id": appid,
                **{field: game.get(field) for field in
                   ("name", "linux", "positive_ratio", "total_reviews")},
            })
        checkpoint = checkpoints / f"{part:06d}.npz" if checkpoints is not None else None
        if checkpoint is not None and checkpoint.exists():
            with np.load(checkpoint) as saved:
                vectors = {key: saved[key] for key in ("single", "chunks", "counts")}
        else:
            vectors = encode_batch(batch, model, batch_size)
            if checkpoint is not None:
                save_arrays(checkpoint, **vectors)
            print(f"Encoded {len(documents):,} games", flush=True)
        single.append(vectors["single"])
        chunks.append(vectors["chunks"])
        counts.append(vectors["counts"])

    if not documents:
        raise ValueError(f"No games in {source}")

    chunk_starts = np.concatenate(([0], np.cumsum(np.concatenate(counts))))
    manifest.update(documents=documents, passage_count=int(chunk_starts[-1]))
    save_arrays(output, manifest=json.dumps(manifest), single=np.concatenate(single),
                chunks=np.concatenate(chunks), chunk_starts=chunk_starts)
    print(f"Saved {len(documents):,} games and {chunk_starts[-1]:,} passages to {output}")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(LINKED))
    parser.add_argument("--output", type=Path, default=INDEX)
    parser.add_argument("--model", default=MODEL_NAME, help="Hub model ID or local model path")
    parser.add_argument("--device", help="Override automatic device selection, e.g. cpu")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--limit", type=int, help="Build a sample index for smoke testing")
    args = parser.parse_args()
    if args.batch_size < 1 or (args.limit is not None and args.limit < 1):
        parser.error("batch size and limit must be positive")
    if not args.input.is_file():
        parser.error(f"missing {args.input}. Build the linked collection with make link.")
    revision = MODEL_REVISION if args.model == MODEL_NAME else None
    build_index(args.input, args.output, load_model(args.model, args.device, revision),
                args.model, args.batch_size, args.limit, revision)


if __name__ == "__main__":
    main()
