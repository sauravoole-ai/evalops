"""Fit on one labeled collection and evaluate against a separate collection."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix
from sklearn.preprocessing import StandardScaler

from imaging import NAMES, analyze
from tools.image_benchmark import resize_and_compress


def load(root, *, small_images=False):
    x, y, seen = [], [], set()
    for label, name in enumerate(("camera", "generated")):
        images = sorted(path for path in (root / name).rglob("*")
                        if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
        if len(images) < 5:
            raise SystemExit(f"{root / name} needs at least 5 images.")
        for path in images:
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).digest()
            if digest in seen:
                raise SystemExit(f"Duplicate file content: {path}")
            seen.add(digest)
            variants = (raw,)
            if small_images:
                variants = (
                    resize_and_compress(raw, short_edge, quality)
                    for short_edge in (80, 96, 112)
                    for quality in (65, 85, 95)
                )
            for variant in variants:
                features, _ = analyze(variant)
                x.append([features[key] for key in NAMES])
                y.append(label)
    return x, np.array(y), seen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("training", type=Path)
    parser.add_argument("holdout", type=Path)
    parser.add_argument("--output", type=Path, default=Path("model.json"))
    parser.add_argument("--small-images", action="store_true", help="Fit an experimental model on reduced and recompressed training copies.")
    args = parser.parse_args()
    train_x, train_y, train_hashes = load(args.training, small_images=args.small_images)
    test_x, test_y, holdout_hashes = load(args.holdout, small_images=args.small_images)
    if train_hashes & holdout_hashes:
        raise SystemExit("Training and holdout contain identical files.")
    scaler = StandardScaler().fit(train_x)
    model = LogisticRegression(class_weight="balanced", max_iter=500).fit(scaler.transform(train_x), train_y)
    probabilities = model.predict_proba(scaler.transform(test_x))[:, 1]
    decided = (probabilities <= 0.2) | (probabilities >= 0.8)
    decisions = probabilities >= 0.8
    artifact = {
        "features": NAMES, "mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
        "weight": model.coef_[0].tolist(), "intercept": float(model.intercept_[0]),
    }
    metrics = {
        "holdout_source_files": len(holdout_hashes),
        "holdout_examples": len(test_y), "decided": int(decided.sum()),
        "coverage": float(decided.mean()),
        "balanced_accuracy_at_0_5": float(balanced_accuracy_score(test_y, probabilities >= 0.5)),
        "confusion_matrix_at_0_5": confusion_matrix(test_y, probabilities >= 0.5, labels=[0, 1]).tolist(),
        "incorrect_decided": int((decisions[decided] != test_y[decided]).sum()),
    }
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(artifact, indent=2) + "\n")
    temporary.replace(args.output)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
