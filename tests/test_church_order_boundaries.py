import json
import re
import unittest

import yaml

from tools.church_orders import import_public_domain_witnesses as orders


class ChurchOrderBoundaries(unittest.TestCase):
    def test_snapshots_rebuild_sections_and_do_not_suggest_verse_starts(self):
        for slug, count in (("didascalia_apostolorum", 26), ("apostolic_church_order", 30)):
            config = orders.TEXTS[slug]
            directory = orders.SOURCE_ROOT / slug
            raw = (directory / config["snapshot"]).read_text(encoding="utf-8")
            sections = orders.PARSERS[config["parser"]](raw)
            self.assertEqual(len(sections), count)
            self.assertEqual(sections, json.loads((directory / "sections.json").read_bytes()))
            for n, section in enumerate(sections, 1):
                with self.subTest(slug=slug, chapter=n):
                    path = orders.TRANSLATION_ROOT / slug / f"{n:03d}.yaml"
                    data = yaml.safe_load(path.read_bytes())
                    prose, = section["paragraphs"]
                    self.assertEqual(data["source"]["text"], prose)
                    self.assertEqual(data["source"]["english_witness"], prose)
                    reading = data["translation"]["text"]
                    self.assertNotRegex(reading, re.compile(r"^\s*\d+\s+", re.MULTILINE))
                    if slug == "didascalia_apostolorum" and n == 21:
                        self.assertTrue(reading.startswith("[v. 10] Wherefore"))
                        self.assertIn("[Mt 28.1, 9 (cf. Jn 20.1,", reading)
                    if slug == "didascalia_apostolorum" and n == 26:
                        self.assertTrue(reading.endswith("generations and ages.\n\nAmen."))
                        self.assertNotIn("Go to the Chronological List", reading)
                    if slug == "apostolic_church_order" and n == 20:
                        self.assertIn("For it is written, 6 By the mouth", reading)
