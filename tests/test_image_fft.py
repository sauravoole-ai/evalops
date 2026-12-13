"""Verify FFT visualization against a known spatial-frequency pattern."""
import base64
import io
import unittest

import numpy as np
from PIL import Image

from imaging import analyze_with_dimensions, analyze_with_fft


class ImageFFTTests(unittest.TestCase):
    def test_sinusoidal_crop_and_residual(self):
        side = 192
        row = np.rint(128 + 40 * np.cos(2 * np.pi * np.arange(side) / 8)).astype(np.uint8)
        pixels = np.tile(row, (side, 1))
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "PNG")
        data = buffer.getvalue()

        features, marker, dimensions, view = analyze_with_fft(data)
        self.assertEqual((features, marker, dimensions), analyze_with_dimensions(data))
        self.assertEqual(base64.b64decode(view["grayscale"]), pixels.tobytes())
        self.assertGreater(features["mid_band"], 0.99)
        spectrum = np.frombuffer(base64.b64decode(view["spectrum"]), dtype=np.uint8).reshape(side, side)
        center = side // 2
        self.assertEqual(spectrum[center, center - side // 8], 255)
        self.assertEqual(spectrum[center, center + side // 8], 255)
        residual = np.frombuffer(base64.b64decode(view["residual"]), dtype=np.uint8).reshape(side - 2, side - 2)
        self.assertGreater(residual[0, 7], 128)
        self.assertLess(residual[0, 3], 128)
