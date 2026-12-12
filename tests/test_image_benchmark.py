import unittest

from tools.image_benchmark import summarize


class ImageBenchmarkTest(unittest.TestCase):
    def test_false_positive_rates_keep_separate_denominators(self):
        report = summarize({
            ("camera", "a.jpg"): "generated",
            ("camera", "b.jpg"): "camera",
            ("camera", "c.jpg"): "inconclusive",
            ("generated", "d.jpg"): "generated",
            ("generated", "e.jpg"): "inconclusive",
        })
        self.assertEqual(report["coverage"], 3 / 5)
        self.assertEqual(report["accuracy_on_decided"], 2 / 3)
        self.assertEqual(report["camera_false_positive_rate_all"], 1 / 3)
        self.assertEqual(report["camera_false_positive_rate_decided"], 1 / 2)

    def test_external_photos_can_all_be_inconclusive(self):
        report = summarize({("camera", "a.jpg"): "inconclusive"})
        self.assertEqual(report["coverage"], 0)
        self.assertEqual(report["camera_false_positive_rate_all"], 0)
        self.assertIsNone(report["camera_false_positive_rate_decided"])
        self.assertIsNone(report["generated_coverage"])
        self.assertIsNone(report["accuracy_on_decided"])
