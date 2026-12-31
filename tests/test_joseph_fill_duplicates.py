"""Check five unambiguous duplicate gap fills, not disputed divisions."""
from pathlib import Path
import subprocess
import unicodedata
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE = "0b6e9ad9a7920d9d22242c52a25dd8e5b3a7b64d"
BOOK = Path("translation/extra_canonical/testaments_twelve_patriarchs/joseph")
GREEK = ROOT / "sources/testaments_twelve_patriarchs/transcribed/normalized_v2/joseph"
# Removed locator, retained locator, chapter of the single underlying Greek span.
FILLS = (
    ("012/001", "011/002", 11),
    ("012/002", "012/003", 11),
    ("020/005", "020/002", 20),
    ("020/009", "020/006", 20),
    ("020/010", "020/007", 20),
)


def letters(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if "α" <= c <= "ω")


def archived(locator):
    path = BOOK / (locator + ".yaml")
    return yaml.safe_load(subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=ROOT))


class JosephFillDuplicates(unittest.TestCase):
    def test_only_an_exact_repeat_was_omitted(self):
        for locator, retained, chapter in FILLS:
            with self.subTest(locator=locator):
                removed = archived(locator)
                self.assertEqual(removed["ai_draft_provenance"]["prompt_id"], "t12p_missing_verses_v1")
                self.assertFalse((ROOT / BOOK / (locator + ".yaml")).exists())
                original = archived(retained)
                kept = yaml.safe_load((ROOT / BOOK / (retained + ".yaml")).read_bytes())
                for field in ("source", "translation"):
                    self.assertEqual(removed[field], original[field])
                    self.assertEqual(kept[field], original[field])
                excerpt = letters(removed["source"]["text"])
                self.assertGreater(len(excerpt), 45)
                witness = (GREEK / f"ch{chapter:02d}.txt").read_text(encoding="utf-8")
                text = " ".join(line for line in witness.splitlines() if not line.startswith("#"))
                self.assertEqual(letters(text).count(excerpt), 1)
