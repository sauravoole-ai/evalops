"""Passive signal measurements for the audio and video workspace."""
import base64
import hashlib
import io
import struct
import wave

import numpy as np

from imaging import analyze


def inspect_audio(data: bytes) -> dict:
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            channels, width, rate = source.getnchannels(), source.getsampwidth(), source.getframerate()
            frames = source.getnframes()
            if channels not in (1, 2) or width not in (1, 2, 4) or not 8000 <= rate <= 96000:
                raise ValueError("Use mono or stereo PCM WAV, 8–96 kHz, with 8-, 16-, or 32-bit samples.")
            if not rate / 4 <= frames <= 30 * rate:
                raise ValueError("Use an audio clip between 0.25 and 30 seconds.")
            raw = source.readframes(frames)
    except (wave.Error, EOFError) as error:
        raise ValueError("Use an uncompressed PCM WAV file.") from error
    if len(raw) != frames * channels * width:
        raise ValueError("The WAV file ends before the declared audio data.")

    samples = np.frombuffer(raw, dtype={1: "u1", 2: "<i2", 4: "<i4"}[width]).astype(np.float32)
    scale = 2 ** (width * 8 - 1)
    if width == 1:
        samples -= scale
    samples = samples.reshape(-1, channels) / scale
    size = 1024
    positions = np.linspace(0, frames - size, min(96, 1 + (frames - size) // 256), dtype=int)
    segments = samples[positions[:, None] + np.arange(size)]
    spectrum = np.abs(np.fft.rfft(segments * np.hanning(size)[None, :, None], axis=1)) ** 2
    power = spectrum[:, 1:, :].mean(axis=2).reshape(-1, 64, 8).mean(axis=2)
    highest = max(float(power.max()), 1e-15)
    db = 10 * np.log10(np.maximum(power / highest, 1e-7))
    return {
        "duration": round(frames / rate, 2), "rate": rate, "channels": channels,
        "peak": round(float(np.max(np.abs(samples))), 4),
        "clipped_pct": round(float(np.mean(np.abs(samples) >= (scale - 1) / scale)) * 100, 3),
        "spectrum": np.rint(np.clip((db + 70) * (255 / 70), 0, 255)).astype(np.uint8).tolist(),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def inspect_video_frames(frames: list) -> list[dict]:
    results = []
    previous = -1
    for frame in frames:
        if frame.timestamp <= previous:
            raise ValueError("Frame timestamps must increase.")
        previous = frame.timestamp
        crop = base64.b64decode(frame.png, validate=True)
        if len(crop) < 24 or crop[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError("Expected a PNG frame sample.")
        width, height = struct.unpack(">II", crop[16:24])
        if width != height or not 64 <= width <= 192:
            raise ValueError("Frame sample dimensions are out of range.")
        features, _ = analyze(crop)
        results.append({
            "timestamp": frame.timestamp,
            "high_frequency": round(100 * (features["high_band"] + features["upper_band"]), 2),
            "residual_rms": round(features["residual_rms"], 5),
        })
    return results
