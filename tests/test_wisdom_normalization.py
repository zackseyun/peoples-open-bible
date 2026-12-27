"""Wisdom: the English and normalized records follow the paged readings once."""
from collections import Counter
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_normalized_deuterocanon_corpus as corpus


class WisdomOverlap(unittest.TestCase):
    def test_normalized_and_english_addresses(self):
        rows, dropped = corpus.normalize_wis(corpus.load_book('WIS'))
        self.assertEqual(len(dropped), 35)
        self.assertEqual(rows, [json.loads(l) for l in
                               (corpus.OUT_DIR / 'WIS.jsonl').read_text().splitlines()])
        counts = Counter(row['chapter'] for row in rows)
        self.assertEqual((len(rows), len(counts), counts[4], counts[17]), (437, 19, 20, 21))
        self.assertEqual([(row['chapter'], row['verse']) for row in rows],
                         [(ch, v) for ch in range(1, 20) for v in range(1, counts[ch] + 1)])
        folder = ROOT / 'translation/deuterocanon/wisdom_of_solomon'
        self.assertEqual({(int(p.parent.name), int(p.stem)) for p in folder.glob('*/*.yaml')},
                         {(row['chapter'], row['verse']) for row in rows})

    def test_cannot_suppress_changed_or_paged_reading(self):
        for edit in ({'greek': 'ἄλλο'}, {'source_pages': [650]}):
            data = corpus.load_book('WIS')
            next(r for r in data if (r['chapter'], r['verse']) == (17, 29)).update(edit)
            with self.assertRaises(ValueError):
                corpus.normalize_wis(data)
