"""Prevent Kodi label-ID collisions in the add-on's bundled translations."""
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STRINGS = ROOT / "resources" / "language"


class LocalizationTests(unittest.TestCase):
    def test_unique_ids_and_disjoint_settings_and_status_labels(self):
        for path in sorted(STRINGS.glob("*/strings.po")):
            with self.subTest(locale=path.parent.name):
                text = path.read_text(encoding="utf-8")
                ids = Counter(re.findall(r'^msgctxt "#(\d+)"$', text, re.M))
                self.assertEqual([], [key for key, count in ids.items() if count != 1])
                self.assertIn('msgctxt "#32094"\nmsgid "Open maintenance menu"', text)
                self.assertIn('msgctxt "#32101"\nmsgid "Automatic maintenance status"', text)
                self.assertTrue({str(i) for i in range(32101, 32109)} <= ids.keys())
