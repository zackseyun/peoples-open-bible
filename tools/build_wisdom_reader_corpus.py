"""Rebuild Wisdom only, after the immutable historical normalization pass."""
import unicodedata
import build_normalized_deuterocanon_corpus as base

OUT_DIR = base.OUT_DIR
load_book = base.load_book


# Only these page-less parser spillovers have an identified, paged parallel.
# Keep the adjudicated OCR stream intact. A future new reading must be reviewed.
WIS_OVERLAP = {(4, 21): (5, 1), **{(17, n): (16, n) for n in range(26, 30)}}


def _wis_letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if c.isalpha())


def normalize_wis(records: list[dict]) -> tuple[list[dict], list[str]]:
    kept: list[dict] = []
    records, dropped = base.normalize_wis(records)
    by_ref = {(int(r["chapter"]), int(r["verse"])): r for r in records}
    for rec in records:
        ch = int(rec["chapter"])
        vs = int(rec["verse"])
        ref = f"WIS {ch}:{vs}"
        if (ch, vs) in WIS_OVERLAP:
            target = WIS_OVERLAP[ch, vs]
            original = by_ref.get(target)
            if rec.get("source_pages") != [] or not original or not original.get("source_pages"):
                raise ValueError(f"Review changed Wisdom source attribution: {ref}")
            a, b = _wis_letters(rec["greek"]), _wis_letters(original["greek"])
            if len(a) < 60 or not (b.startswith(a) if ch == 4 else a == b):
                raise ValueError(f"Review changed Wisdom overlap: {ref}")
            dropped.append(f"{ref} — unpaged overlap with WIS {target[0]}:{target[1]}")
            continue
        kept.append(rec)
    return kept, dropped


if __name__ == "__main__":
    rows, _ = normalize_wis(load_book("WIS"))
    base.write_book("WIS", rows)
