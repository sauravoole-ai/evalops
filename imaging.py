"""DSP features and a portable, optional trained classifier."""
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

NAMES = (
    "low_band", "mid_band", "high_band", "upper_band", "spectral_slope",
    "spectral_peak", "horizontal_residual", "vertical_residual",
    "residual_rms", "residual_tail",
)
SIZE = 192
MAX_PIXELS = 24_000_000


def analyze(data: bytes) -> tuple[dict, str | None]:
    features, marker, _ = analyze_with_dimensions(data)
    return features, marker


def analyze_with_dimensions(data: bytes) -> tuple[dict, str | None, tuple[int, int]]:
    with Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as source:
        width, height = source.size
        if width * height > MAX_PIXELS:
            raise ValueError("Images must be under 24 megapixels.")
        if getattr(source, "is_animated", False):
            raise ValueError("Use a still JPEG, PNG or WebP.")
        tags = [source.info.get("Software"), source.getexif().get(305)]
        marker = next(
            (name for name in ("stable diffusion", "midjourney", "dall-e", "comfyui", "automatic1111")
             if any(isinstance(tag, str) and name in tag.casefold() for tag in tags)),
            None,
        )
        image = ImageOps.exif_transpose(source)
        width, height = image.size
        side = min(width, height, SIZE)
        if side < 64:
            raise ValueError("Images need at least 64 pixels on each side.")
        x, y = (width - side) // 2, (height - side) // 2
        patch = np.asarray(image.crop((x, y, x + side, y + side)).convert("L"), dtype=float) / 255

    window = np.hanning(side)
    spectrum = np.abs(np.fft.fftshift(np.fft.fft2((patch - patch.mean()) * window[:, None] * window))) ** 2
    frequencies = np.fft.fftshift(np.fft.fftfreq(side))
    radius = np.hypot(frequencies[:, None], frequencies[None, :])
    active = (radius > 0.025) & (radius <= 0.5)
    total = max(float(spectrum[active].sum()), 1e-12)
    edges = [0.025, 0.075, 0.15, 0.3, 0.5]
    bands = [float(spectrum[(radius > low) & (radius <= high)].sum() / total)
             for low, high in zip(edges, edges[1:])]
    radial_edges = np.linspace(0.035, 0.48, 19)
    radial = np.array([spectrum[(radius >= low) & (radius < high)].mean()
                       for low, high in zip(radial_edges, radial_edges[1:])])
    slope = float(np.polyfit(np.log((radial_edges[:-1] + radial_edges[1:]) / 2),
                            np.log(np.maximum(radial, 1e-12)), 1)[0])
    core = patch[1:-1, 1:-1]
    dx = 2 * core - patch[1:-1, :-2] - patch[1:-1, 2:]
    dy = 2 * core - patch[:-2, 1:-1] - patch[2:, 1:-1]
    residual = dx + dy
    values = [*bands, slope, float(np.max(radial[4:] / np.maximum(radial[3:-1], 1e-12))),
              float(np.mean(np.abs(dx))), float(np.mean(np.abs(dy))),
              float(np.sqrt(np.mean(residual ** 2))), float(np.quantile(np.abs(residual), 0.95))]
    return dict(zip(NAMES, values)), marker, (width, height)


def classify(features: dict, model_path: Path) -> tuple[float | None, str]:
    if not model_path.is_file():
        return None, "Inconclusive"
    model = json.loads(model_path.read_text())
    if tuple(model["features"]) != NAMES:
        raise ValueError("Classifier feature version does not match.")
    vector = np.array([features[name] for name in NAMES])
    standardized = (vector - model["mean"]) / model["scale"]
    logit = float(standardized @ model["weight"] + model["intercept"])
    score = float(1 / (1 + np.exp(-np.clip(logit, -40, 40))))
    verdict = "Likely AI-generated" if score >= 0.8 else "Likely camera photo" if score <= 0.2 else "Inconclusive"
    return score, verdict
