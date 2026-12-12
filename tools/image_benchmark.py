"""Evaluate the shipped image classifier without refitting it."""

import argparse
import hashlib
import io
import json
from pathlib import Path

from PIL import Image

from imaging import analyze, classify

LABELS = ("camera", "generated")
VERDICTS = {
    "Likely camera photo": "camera",
    "Likely AI-generated": "generated",
    "Inconclusive": "inconclusive",
}


def indexed_images(directory):
    images = {}
    for label in LABELS:
        group = sorted((directory / label).glob("*.jpg"))
        if not group:
            raise ValueError(f"No JPEG images in {directory / label}.")
        images.update({(label, path.name): path for path in group})
    return images


def resize_and_compress(data):
    with Image.open(io.BytesIO(data)) as image:
        scale = min(1, 96 / min(image.size))
        size = tuple(round(side * scale) for side in image.size)
        resized = image.resize(size, Image.Resampling.LANCZOS)
        output = io.BytesIO()
        resized.save(output, format="JPEG", quality=65)
        return output.getvalue()


def summarize(outcomes):
    counts = {label: dict.fromkeys(VERDICTS.values(), 0) for label in LABELS}
    for (label, _), verdict in outcomes.items():
        counts[label][verdict] += 1

    camera = counts["camera"]
    generated = counts["generated"]
    total = len(outcomes)
    decided = total - camera["inconclusive"] - generated["inconclusive"]
    camera_decided = camera["camera"] + camera["generated"]
    generated_decided = generated["camera"] + generated["generated"]
    camera_total = sum(camera.values())
    generated_total = sum(generated.values())
    return {
        "samples": total,
        "counts_by_actual_label": counts,
        "decided": decided,
        "coverage": decided / total,
        "accuracy_on_decided": (camera["camera"] + generated["generated"]) / decided if decided else None,
        "camera_coverage": camera_decided / camera_total if camera_total else None,
        "generated_coverage": generated_decided / generated_total if generated_total else None,
        "camera_false_positive_rate_all": camera["generated"] / camera_total if camera_total else None,
        "camera_false_positive_rate_decided": camera["generated"] / camera_decided if camera_decided else None,
    }


def evaluate(paths, model_path, transform=None):
    outcomes = {}
    for key, path in paths.items():
        data = path.read_bytes()
        features, _ = analyze(transform(data) if transform else data)
        _, verdict = classify(features, model_path)
        outcomes[key] = VERDICTS[verdict]
    return outcomes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="Directory with paired holdout/ and compressed/ samples.")
    parser.add_argument("--model", type=Path, default=Path("models/tiny-genimage-baseline.json"))
    options = parser.parse_args()
    if not options.model.is_file():
        parser.error(f"Model file does not exist: {options.model}")
    reference = indexed_images(options.dataset / "holdout")
    compressed = indexed_images(options.dataset / "compressed")
    if reference.keys() != compressed.keys():
        parser.error("JPEG 92 and JPEG 65 conditions must contain the same labeled samples.")

    baseline = evaluate(reference, options.model)
    conditions = {
        "jpeg_92": baseline,
        "jpeg_65": evaluate(compressed, options.model),
        "short_edge_at_most_96_then_jpeg_65": evaluate(reference, options.model, resize_and_compress),
    }
    metrics = {}
    for name, outcomes in conditions.items():
        metrics[name] = summarize(outcomes)
        metrics[name]["verdicts_changed_vs_jpeg_92"] = sum(outcomes[key] != verdict for key, verdict in baseline.items())
    external = {("camera", path.name): path for path in sorted((options.dataset / "external_camera").glob("*.jpg"))}
    if len(external) != 40:
        parser.error("Expected 40 photographs in the external_camera sample.")
    print(json.dumps({
        "model_sha256": hashlib.sha256(options.model.read_bytes()).hexdigest(),
        "samples_by_class": {label: sum(key[0] == label for key in reference) for label in LABELS},
        "conditions": metrics,
        "external_camera_jpeg_92": summarize(evaluate(external, options.model)),
    }, indent=2))


if __name__ == "__main__":
    main()
