"""Fetch a small labeled academic benchmark from the Tiny-GenImage dataset viewer."""
import io
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from PIL import Image, ImageOps

DATASET = "TheKernel01/Tiny-GenImage"
HOLDOUT_GENERATOR = 4  # Midjourney, according to the dataset class index.


def fetch(url):
    for delay in (1, 3, None):
        try:
            with urlopen(url, timeout=45) as response:
                return response.read()
        except (HTTPError, URLError, TimeoutError):
            if delay is None:
                raise
            time.sleep(delay)


def collect(split, directory, quota, held_out):
    counts = {"camera": 0, "generated": 0}
    generators = set()
    for offset in range(0, 2400, 100):
        query = urlencode(dict(dataset=DATASET, config="default", split=split, offset=offset, length=100))
        entries = json.loads(fetch("https://datasets-server.huggingface.co/rows?" + query))["rows"]
        if not entries:
            break
        for entry in entries:
            row = entry["row"]
            generated = row["label"] == 1
            group = "generated" if generated else "camera"
            generator = row["generator"]
            if counts[group] >= quota or (generated and (generator == HOLDOUT_GENERATOR) != held_out):
                continue
            if group == "camera" and row["label"] != 0:
                raise ValueError("Unexpected dataset label.")
            source = row["image"]
            if min(source["width"], source["height"]) < 64:
                continue
            with Image.open(io.BytesIO(fetch(source["src"]))) as image:
                image = ImageOps.exif_transpose(image).convert("RGB")
                target = directory / group
                target.mkdir(parents=True, exist_ok=True)
                image.save(target / f"{entry['row_idx']:05}.jpg", quality=92)
                if held_out:
                    compressed = directory.with_name("compressed") / group
                    compressed.mkdir(parents=True, exist_ok=True)
                    image.save(compressed / f"{entry['row_idx']:05}.jpg", quality=65)
            counts[group] += 1
            if generated:
                generators.add(generator)
            if all(count == quota for count in counts.values()):
                return {"counts": counts, "generators": sorted(generators)}
    raise RuntimeError(f"Could not fill {split} quotas: {counts}")


if __name__ == "__main__":
    root = Path("datasets")
    metadata = {
        "dataset": DATASET,
        "training": collect("train", root / "training", 120, False),
        "holdout": collect("validation", root / "holdout", 40, True),
    }
    (root / "sampling.json").write_text(json.dumps(metadata, indent=2) + "\n")
