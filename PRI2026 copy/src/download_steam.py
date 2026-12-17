"""Download games.json of the Steam Games Dataset (FronkonGames) from Kaggle.

Output: data/raw/games.json
        data/raw/steam_download.json  (Kaggle version, dates, size and SHA-256)

Kaggle only serves the latest version of this dataset, which is updated weekly.
The version and the SHA-256 of the file are recorded so that a kept copy can be
checked against the one used in the report. No Kaggle account is needed.
"""

import datetime
import hashlib
import json
import os

from common import RAW_DIR, STEAM_RAW, make_session

DATASET = "fronkongames/steam-games-dataset"
VIEW_URL = f"https://www.kaggle.com/api/v1/datasets/view/{DATASET}"
DOWNLOAD_URL = f"https://www.kaggle.com/api/v1/datasets/download/{DATASET}/games.json"
METADATA = f"{RAW_DIR}/steam_download.json"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    os.makedirs(RAW_DIR, exist_ok=True)
    session = make_session()
    info = session.get(VIEW_URL, timeout=60).json()
    if not os.path.exists(STEAM_RAW):
        partial = STEAM_RAW + ".part"
        with session.get(DOWNLOAD_URL, stream=True, timeout=300) as response:
            response.raise_for_status()
            with open(partial, "wb") as file:
                for block in response.iter_content(1 << 20):
                    file.write(block)
        os.replace(partial, STEAM_RAW)
    metadata = {
        "dataset": DATASET,
        "version": info.get("currentVersionNumber"),
        "kaggle_last_updated": info.get("lastUpdated"),
        "downloaded": datetime.date.today().isoformat(),
        "bytes": os.path.getsize(STEAM_RAW),
        "sha256": sha256(STEAM_RAW),
    }
    with open(METADATA, "w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=2)
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
