"""Fetch small image samples for training and benchmarking the DSP classifier."""
import argparse
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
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


def rows(dataset, split, offset, length):
    query = urlencode(dict(dataset=dataset, config="default", split=split, offset=offset, length=length))
    return json.loads(fetch("https://datasets-server.huggingface.co/rows?" + query))["rows"]


def save_jpegs(samples):
    def save(sample):
        source, target, compressed = sample
        with Image.open(io.BytesIO(fetch(source["src"]))) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            target.parent.mkdir(parents=True, exist_ok=True)
            image.save(target, quality=92)
            if compressed:
                compressed.parent.mkdir(parents=True, exist_ok=True)
                image.save(compressed, quality=65)

    with ThreadPoolExecutor(max_workers=8) as workers:
        for _ in workers.map(save, samples):
            pass


def collect(split, directory, quota, held_out, *, start=0):
    selected = {"camera": [], "generated": []}
    generators = set()
    samples = []
    for offset in range(start, 2400, 100):
        entries = rows(DATASET, split, offset, 100)
        if not entries:
            break
        for entry in entries:
            row = entry["row"]
            if row["label"] not in (0, 1):
                raise ValueError("Unexpected dataset label.")
            generated = row["label"] == 1
            group = "generated" if generated else "camera"
            generator = row["generator"]
            if len(selected[group]) >= quota or (generated and (generator == HOLDOUT_GENERATOR) != held_out):
                continue
            source = row["image"]
            if min(source["width"], source["height"]) < 64:
                continue
            index = entry["row_idx"]
            filename = f"{index:05}.jpg"
            compressed = directory.with_name("compressed") / group / filename if held_out else None
            samples.append((source, directory / group / filename, compressed))
            selected[group].append(index)
            if generated:
                generators.add(generator)
        if all(len(indices) == quota for indices in selected.values()):
            save_jpegs(samples)
            return {"split": split, "row_indices": selected,
                    "counts": {group: len(indices) for group, indices in selected.items()},
                    "generators": sorted(generators)}
    raise RuntimeError(f"Could not fill {split} quotas.")


def collect_external_camera(directory, *, start=0):
    dataset = "timm/oxford-iiit-pet"
    entries = rows(dataset, "test", start, 40)
    if len(entries) != 40 or any(min(entry["row"]["image"][axis] for axis in ("height", "width")) < 64
                                 for entry in entries):
        raise RuntimeError("Expected 40 usable photographs in the external sample.")
    save_jpegs([(entry["row"]["image"], directory / f"{entry['row_idx']:05}.jpg", None)
                for entry in entries])
    return {"dataset": dataset, "split": "test", "count": len(entries),
            "image_ids": [entry["row"]["image_id"] for entry in entries]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("datasets"))
    parser.add_argument("--holdout-only", action="store_true")
    parser.add_argument("--fresh-holdout", action="store_true",
                        help="Sample later validation rows and a separate block of pet photos.")
    args = parser.parse_args()
    root = args.output
    metadata = {"dataset": DATASET}
    if not args.holdout_only:
        metadata["training"] = collect("train", root / "training", 120, False)
    metadata["holdout"] = collect("validation", root / "holdout", 40, True,
                                  start=600 if args.fresh_holdout else 0)
    metadata["external_camera"] = collect_external_camera(root / "external_camera",
                                                         start=40 if args.fresh_holdout else 0)
    (root / "sampling.json").write_text(json.dumps(metadata, indent=2) + "\n")
