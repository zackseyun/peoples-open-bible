#!/usr/bin/env python3
"""Apply/check the exact, contextual reconsideration of the 397 earlier records.

No runtime string replacement. The reviewed plan pins every input and output;
preflight every record before writing any. Never mutate historical source layers.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from datetime import datetime, timezone
try:
    from tools import reorientation_policy as prior
except ImportError:
    import reorientation_policy as prior

ROOT = Path(__file__).resolve().parents[1]
POLICY = 'repentance-contextual-2026-10-13'
PLAN_REL = 'config/terminology/repentance-contextual-2026-10-13.json'
PLAN = ROOT / PLAN_REL
REPORT = 'docs/REPENTANCE_REASSESSMENT_2026-10-13.md'
SHA = lambda text: hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()
FIELDS = ('translation', 'lexical_decisions', 'theological_decisions',
          'simplification_decisions', 'interpretive_expansions', 'retained_terms',
          'translation_notes', 'terminology_revision', 'status', 'cross_check')

@lru_cache(maxsize=1)
def plan_by_path():
    return {r['path']: r for r in json.loads(PLAN.read_text())['records']}

HERMAS_OPENING = 'translation/extra_canonical/shepherd_of_hermas/001.yaml'
HERMAS_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-followup-20261103.v1.json'
HERMAS_FOLLOWUP_SHA256 = 'af22e9c33cd6b6e6750804f3c07f417f7a74bde5eca5e6d7df2d31ef21d786fe'
HERMAS_ELEVEN = 'translation/extra_canonical/shepherd_of_hermas/040.yaml'
HERMAS_ELEVEN_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-eleven-followup-20261104.v1.json'
HERMAS_ELEVEN_FOLLOWUP_SHA256 = '103ae3f5018c0da809ecbe3a4a7443ae433cfd8a06751920e2f56d8053980016'
HERMAS_FOUR = 'translation/extra_canonical/shepherd_of_hermas/031.yaml'
HERMAS_FOUR_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-four-followup-20261104.v1.json'
HERMAS_FOUR_FOLLOWUP_SHA256 = '7f36ca786b1a97bb882e0fd9beb8f45d5e8666d9b1a1d27065d002456c504839'
HERMAS_FOUR_I = 'translation/extra_canonical/shepherd_of_hermas/029.yaml'
HERMAS_FOUR_I_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-four-029-followup-20261104.v1.json'
HERMAS_FOUR_I_FOLLOWUP_SHA256 = 'deeb3b0a7eaa7a562553c16101f544b756caffc9b2470a374368fc722f4e4784'
HERMAS_FOUR_II = 'translation/extra_canonical/shepherd_of_hermas/030.yaml'
HERMAS_FOUR_II_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-four-030-followup-20261104.v1.json'
HERMAS_FOUR_II_FOLLOWUP_SHA256 = '31276ad2748da97de08e1f13f14b5fb5f7d270a25b729c0acc798ed63162278d'
HERMAS_NINE = 'translation/extra_canonical/shepherd_of_hermas/036.yaml'
HERMAS_NINE_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-nine-followup-20261104.v1.json'
HERMAS_NINE_FOLLOWUP_SHA256 = '218263f33ed55faf6cf64d083fb2b5a0f592f415ea5709a2498a545add37df44'
HERMAS_TEN_II = 'translation/extra_canonical/shepherd_of_hermas/038.yaml'
HERMAS_TEN_II_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-ten-ii-followup-20261104.v1.json'
HERMAS_TEN_II_FOLLOWUP_SHA256 = 'a112f8301f8d8423159d0889dd693d4af4d662e6ecf8ef5f0eb261fe76ff3ffc'
HERMAS_TWELVE_IV = 'translation/extra_canonical/shepherd_of_hermas/044.yaml'
HERMAS_TWELVE_IV_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-twelve-iv-followup-20261104.v1.json'
HERMAS_TWELVE_IV_FOLLOWUP_SHA256 = 'ad85111721c260cdfe18b20c1e280f9d525e5ccc606c53160362a74e7fb92502'
HERMAS_TWELVE_VI = 'translation/extra_canonical/shepherd_of_hermas/046.yaml'
HERMAS_TWELVE_VI_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-twelve-vi-followup-20261104.v1.json'
HERMAS_TWELVE_VI_FOLLOWUP_SHA256 = 'cbc66541994a655ccfaaf57d36f5bc1aaca8f4959450e6385249d4befc214927'

HERMAS_SIX_II = 'translation/extra_canonical/shepherd_of_hermas/055.yaml'
HERMAS_SIX_II_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-six-ii-followup-20261104.v1.json'
HERMAS_SIX_II_FOLLOWUP_SHA256 = '784ff089584c9449e515a8a37784f8ba480dc124b1cfade3d70bbeb42f636b0f'

HERMAS_SEVEN = 'translation/extra_canonical/shepherd_of_hermas/059.yaml'
HERMAS_SEVEN_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-seven-followup-20261104.v1.json'
HERMAS_SEVEN_FOLLOWUP_SHA256 = '79f5c4faea2cd2d12efab363d7657e637632ce0aec7e513dc98692c9015b74c6'

HERMAS_EIGHT_I = 'translation/extra_canonical/shepherd_of_hermas/060.yaml'
HERMAS_EIGHT_I_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-eight-i-followup-20261104.v1.json'
HERMAS_EIGHT_I_FOLLOWUP_SHA256 = '5885c116ca907b91e78125ce0fe702b7e6f58d30207707d555cfd4487b9ec72c'

HERMAS_VISION_THREE = 'translation/extra_canonical/shepherd_of_hermas/011.yaml'
HERMAS_VISION_THREE_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-vision-three-followup-20261104.v1.json'
HERMAS_VISION_THREE_FOLLOWUP_SHA256 = '48dc908e3804441b20e3f8fc7934896294b069a49b3fb1fb0c3f6b44fbc3b1d5'

HERMAS_FIRST_HOUSEHOLD = 'translation/extra_canonical/shepherd_of_hermas/003.yaml'
HERMAS_FIRST_HOUSEHOLD_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-first-household-followup-20261104.v1.json'
HERMAS_FIRST_HOUSEHOLD_FOLLOWUP_SHA256 = 'd1ce1ea7460c5a98494725fc2d53402bddfc41728833ece534baa442752997b1'

HERMAS_SECOND_WARNING = 'translation/extra_canonical/shepherd_of_hermas/006.yaml'
HERMAS_SECOND_WARNING_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-second-warning-followup-20261104.v1.json'
HERMAS_SECOND_WARNING_FOLLOWUP_SHA256 = '1a45efce88bcf8305cf79a8324b02eff6a50e49b6377f8aebc6a603766ed73a4'

HERMAS_STONES_MEANING = 'translation/extra_canonical/shepherd_of_hermas/013.yaml'
HERMAS_STONES_MEANING_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-stones-meaning-followup-20261105.v1.json'
HERMAS_STONES_MEANING_FOLLOWUP_SHA256 = '337f668d626b7d4f0cc060947389eb44bd20f94383654a163905022eba1aa76e'

HERMAS_REPENTANCE_TRANSFER = 'translation/extra_canonical/shepherd_of_hermas/015.yaml'
HERMAS_REPENTANCE_TRANSFER_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-repentance-transfer-followup-20261105.v1.json'
HERMAS_REPENTANCE_TRANSFER_FOLLOWUP_SHA256 = '5adb15063e79b60bebe752fefa1d4cefb87f8340d3b9837e4aef356ff3cf12c9'

HERMAS_FOUR_FEET_REVELATION = 'translation/extra_canonical/shepherd_of_hermas/021.yaml'
HERMAS_FOUR_FEET_REVELATION_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-four-feet-revelation-followup-20261105.v1.json'
HERMAS_FOUR_FEET_REVELATION_FOLLOWUP_SHA256 = 'df635417e1791657c3424ade0d6498d44953c0c15395d4e273b7a2af00612aed'

HERMAS_FOURTH_VISION_BEAST = 'translation/extra_canonical/shepherd_of_hermas/022.yaml'
HERMAS_FOURTH_VISION_BEAST_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-fourth-vision-beast-followup-20261105.v1.json'
HERMAS_FOURTH_VISION_BEAST_FOLLOWUP_SHA256 = '346dbeb1bf6b02aeb66a95f6518895fbb4fa5ffa720539aff36470528211dee4'

HERMAS_SHEPHERD_INTRODUCTION = 'translation/extra_canonical/shepherd_of_hermas/025.yaml'
HERMAS_SHEPHERD_INTRODUCTION_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-shepherd-introduction-followup-20261105.v1.json'
HERMAS_SHEPHERD_INTRODUCTION_FOLLOWUP_SHA256 = '24c13d904ddb9f1c4e1405897c80d34c1e890f52341a6f1d6f3446550d939f26'

HERMAS_SECOND_MANDATE = 'translation/extra_canonical/shepherd_of_hermas/027.yaml'
HERMAS_SECOND_MANDATE_FOLLOWUP = 'sources/shepherd_of_hermas/repair/contextual-policy-second-mandate-followup-20261105.v1.json'
HERMAS_SECOND_MANDATE_FOLLOWUP_SHA256 = '99e5554467f46ec06d7e453b4d5b9f5b9b1aa3939f69edb5d8874d81384b91c0'

def historical_view(path, doc):
    """Validate one exact later source repair before projecting its history.

    The 397-record terminology plan stays immutable. Its original source and
    English remain the historical contract; each later repair is separately
    pinned, never accepted from a mutable hash in the live verse itself.
    Original judgments and metadata remain subject to the historical checks.
    The Mandate 4 and 11 repairs additionally pin their complete records before
    replacing obsolete annotations or provenance in the projected view.
    """
    name = Path(path).resolve().relative_to(ROOT).as_posix()
    if name == 'translation/extra_canonical/didascalia_apostolorum/021.yaml':
        # One soft line break in a Matthew citation makes the chapter compiler
        # discard everything before a spurious verse 9. Pin both entire records
        # and reverse that one layout change for the earlier terminology audit.
        before = '6367b765a984eeeaa2552a36cdd8423689a357d5cb4acfce87e71d375e6088be'
        after = '3007e916d72d44d141f825a114327b8218d968c97c04b48a92b65770983078a9'
        if prior.digest(doc) == before:
            return doc
        if prior.digest(doc) != after:
            raise ValueError('Didascalia 21 differs from the exact line-wrap repair')
        historical = copy.deepcopy(doc)
        marker = '[Mt 28.1, 9 (cf. Jn 20.1,'
        for group, key in (('source', 'text'), ('source', 'english_witness'), ('translation', 'text')):
            text = historical[group][key]
            if text.count(marker) != 1:
                raise ValueError('Expected a single Matthew citation in Didascalia 21')
            historical[group][key] = text.replace(marker, '[Mt 28.1,\n9 (cf. Jn 20.1,')
        if prior.digest(historical) != before:
            raise ValueError('Didascalia 21 does not reproduce the reviewed record')
        return historical
    followups = {
        HERMAS_SECOND_MANDATE: (HERMAS_SECOND_MANDATE_FOLLOWUP, HERMAS_SECOND_MANDATE_FOLLOWUP_SHA256),
        HERMAS_SHEPHERD_INTRODUCTION: (HERMAS_SHEPHERD_INTRODUCTION_FOLLOWUP, HERMAS_SHEPHERD_INTRODUCTION_FOLLOWUP_SHA256),
        HERMAS_FOURTH_VISION_BEAST: (HERMAS_FOURTH_VISION_BEAST_FOLLOWUP, HERMAS_FOURTH_VISION_BEAST_FOLLOWUP_SHA256),
        HERMAS_FOUR_FEET_REVELATION: (HERMAS_FOUR_FEET_REVELATION_FOLLOWUP, HERMAS_FOUR_FEET_REVELATION_FOLLOWUP_SHA256),
        HERMAS_REPENTANCE_TRANSFER: (HERMAS_REPENTANCE_TRANSFER_FOLLOWUP, HERMAS_REPENTANCE_TRANSFER_FOLLOWUP_SHA256),
        HERMAS_STONES_MEANING: (HERMAS_STONES_MEANING_FOLLOWUP, HERMAS_STONES_MEANING_FOLLOWUP_SHA256),
        HERMAS_SECOND_WARNING: (HERMAS_SECOND_WARNING_FOLLOWUP, HERMAS_SECOND_WARNING_FOLLOWUP_SHA256),
        HERMAS_FIRST_HOUSEHOLD: (HERMAS_FIRST_HOUSEHOLD_FOLLOWUP, HERMAS_FIRST_HOUSEHOLD_FOLLOWUP_SHA256),
        HERMAS_VISION_THREE: (HERMAS_VISION_THREE_FOLLOWUP, HERMAS_VISION_THREE_FOLLOWUP_SHA256),
        HERMAS_OPENING: (HERMAS_FOLLOWUP, HERMAS_FOLLOWUP_SHA256),
        HERMAS_ELEVEN: (HERMAS_ELEVEN_FOLLOWUP, HERMAS_ELEVEN_FOLLOWUP_SHA256),
        HERMAS_FOUR: (HERMAS_FOUR_FOLLOWUP, HERMAS_FOUR_FOLLOWUP_SHA256),
        HERMAS_FOUR_I: (HERMAS_FOUR_I_FOLLOWUP, HERMAS_FOUR_I_FOLLOWUP_SHA256),
        HERMAS_FOUR_II: (HERMAS_FOUR_II_FOLLOWUP, HERMAS_FOUR_II_FOLLOWUP_SHA256),
        HERMAS_NINE: (HERMAS_NINE_FOLLOWUP, HERMAS_NINE_FOLLOWUP_SHA256),
        HERMAS_TEN_II: (HERMAS_TEN_II_FOLLOWUP, HERMAS_TEN_II_FOLLOWUP_SHA256),
        HERMAS_TWELVE_IV: (HERMAS_TWELVE_IV_FOLLOWUP, HERMAS_TWELVE_IV_FOLLOWUP_SHA256),
        HERMAS_TWELVE_VI: (HERMAS_TWELVE_VI_FOLLOWUP, HERMAS_TWELVE_VI_FOLLOWUP_SHA256),
        HERMAS_SIX_II: (HERMAS_SIX_II_FOLLOWUP, HERMAS_SIX_II_FOLLOWUP_SHA256),
        HERMAS_SEVEN: (HERMAS_SEVEN_FOLLOWUP, HERMAS_SEVEN_FOLLOWUP_SHA256),
        HERMAS_EIGHT_I: (HERMAS_EIGHT_I_FOLLOWUP, HERMAS_EIGHT_I_FOLLOWUP_SHA256),
    }
    if name not in followups:
        return doc
    item = plan_by_path()[name]
    source = doc.get('source') or {}
    text = doc.get('translation', {}).get('text')
    if prior.digest(source) == item['source_sha256'] and text == item['after_text']:
        return doc
    record, expected_sha256 = followups[name]
    raw = (ROOT / record).read_bytes()
    if SHA(raw) != expected_sha256:
        raise ValueError('Hermas source-repair decision pin differs')
    repair = json.loads(raw)
    if (repair['path'] != name or
        prior.digest(repair['before_source']) != item['source_sha256'] or
        repair['before_text'] != item['after_text']):
        raise ValueError('Hermas repair does not preserve the historical terminology input')
    if source != repair['after_source'] or text != repair['after_text']:
        raise ValueError('Hermas source/text differs from exact later repair')
    if name in (HERMAS_SECOND_MANDATE, HERMAS_SHEPHERD_INTRODUCTION, HERMAS_FOURTH_VISION_BEAST, HERMAS_FOUR_FEET_REVELATION, HERMAS_REPENTANCE_TRANSFER, HERMAS_STONES_MEANING, HERMAS_SECOND_WARNING, HERMAS_FIRST_HOUSEHOLD, HERMAS_OPENING, HERMAS_VISION_THREE, HERMAS_ELEVEN, HERMAS_FOUR, HERMAS_FOUR_I, HERMAS_FOUR_II, HERMAS_NINE, HERMAS_TEN_II, HERMAS_TWELVE_IV, HERMAS_TWELVE_VI, HERMAS_SIX_II, HERMAS_SEVEN, HERMAS_EIGHT_I):
        # This repair replaces obsolete lacuna annotations and generation
        # provenance as well as restoring the missing paragraphs. Pin the
        # complete new record before exposing the original review contract.
        historical = repair['before_record']
        if (prior.digest(doc) != repair['after_record_sha256'] or
            historical['source'] != repair['before_source'] or
            historical['translation']['text'] != repair['before_text']):
            raise ValueError('Hermas record differs from exact later repair')
        return copy.deepcopy(historical)
    result = copy.deepcopy(doc)
    result['source'] = repair['before_source']
    result['translation']['text'] = repair['before_text']
    return result

def approved_errors(path, doc):
    """Check committed output, not a mutable hash supplied by the record itself."""
    try:
        name = Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return ['Reassessment path outside canonical root']
    item = plan_by_path().get(name)
    meta = doc.get('terminology_revision') or {}
    if item is None:
        return ['Unknown reassessment record'] if meta.get('current_policy_id') == POLICY else []
    try:
        doc = historical_view(path, doc)
    except (ValueError, OSError, KeyError) as exc:
        return [str(exc)]
    errors = []
    if meta.get('current_policy_id') != POLICY:
        return ['Contextual repentance review has not been applied']
    if doc.get('translation', {}).get('text') != item['after_text']:
        errors.append('Reader text differs from exact contextual repentance decision')
    if prior.digest(doc.get('source') or {}) != item['source_sha256']:
        errors.append('Recorded source differs from reviewed source')
    marker = item['reader_note_marker']
    notes = [n for n in doc['translation'].get('footnotes', []) if n.get('marker') == marker]
    if len(notes) != 1 or notes[0].get('text') != item['reader_note']:
        errors.append('Contextual reader explanation differs from reviewed note')
    for update in item['lexical_updates']:
        entries = doc.get('lexical_decisions') or []
        if (len(entries) <= update['index'] or
            entries[update['index']].get('source_word') != update['source_word'] or
            entries[update['index']].get('chosen') != update['after_chosen']):
            errors.append('Live lexical decision differs from reviewed choice')
    if meta.get('after_text_sha256') != item['after_text_sha256']:
        errors.append('Revision output hash differs from plan')
    return errors

def superseded(item):
    """Remove only the previous policy's live judgments; archive them first."""
    if not isinstance(item, dict):
        return False
    return (item.get('doctrine_reference') == 'DOCTRINE.md: Reorientation terminology (2026-10-11)'
            or item.get('issue') == 'Context-sensitive reorientation terminology'
            or item.get('term') == 'reorient / reorientation'
            or item.get('pob_phrase') == 'reorient / reorientation'
            or item.get('risk') == 'Reorient is less common English and explicit Godward wording is a contextual expansion.'
            or item.get('reasoning_layer_used') == 'Maintainer-approved contextual wording follow-up')

def build_record(doc, item, baseline, timestamp):
    result = copy.deepcopy(doc)
    for field in FIELDS:
        if field in doc:
            # Whole translation is available at the pinned input. Avoid duplicating
            # 100k-character historical chapters in every later audit record.
            entry = {'field': field, 'archived_by': POLICY, 'baseline_commit': baseline,
                     'baseline_path': item['path'], 'sha256': prior.digest(doc[field]),
                     'certifies_this_candidate': False}
            if field != 'translation':
                entry['value'] = copy.deepcopy(doc[field])
            result.setdefault('review_history', []).append(entry)
    result['translation']['text'] = item['after_text']
    for note in result['translation'].get('footnotes', []):
        if note['marker'] == item['reader_note_marker']:
            note['text'] = item['reader_note']
        elif item['id'] == 'MAN.1.8' and 'did not set reorientation' in note.get('text', ''):
            note['text'] = 'Or "did not set repentance before the righteous." The Greek verb can mean "set" or "appoint"; preserve the negation.'
        elif item['id'] == 'WIS.12.10' and 'opportunity for reorientation' in note.get('text', ''):
            note['text'] = 'Or "you were giving an opportunity for repentance." Greek topos supplies the image of room or place.'
        elif item['id'] == 'MAT.3.2' and '"Toward God" makes' in note.get('text', ''):
            note['text'] = 'Repent calls for changed disposition and conduct in response to the kingdom proclamation, not merely regret or a different opinion.'
    for update in item['lexical_updates']:
        lex = result['lexical_decisions'][update['index']]
        if lex.get('source_word') != update['source_word'] or lex.get('chosen') != update['before_chosen']:
            raise ValueError('Lexical input drift: ' + item['path'])
        alternatives = list(lex.get('alternatives') or [])
        if update['before_chosen'] != update['after_chosen'] and update['before_chosen'] not in alternatives:
            alternatives.insert(0, update['before_chosen'])
        lex.update(chosen=update['after_chosen'], alternatives=alternatives,
                   rationale=item['rationale'] + ' Contextual editorial assessment, not independent scholarly certification.',
                   lexicon='Recorded source/witness and contextual review; see ' + REPORT,
                   doctrine_reference='DOCTRINE.md: Repentance terminology (2026-10-13)')
    for field in ('theological_decisions', 'simplification_decisions', 'interpretive_expansions', 'retained_terms'):
        if isinstance(result.get(field), list):
            result[field] = [x for x in result[field] if not superseded(x)]
    if isinstance(result.get('translation_notes'), dict):
        for key, value in result['translation_notes'].items():
            if isinstance(value, list):
                result['translation_notes'][key] = [x for x in value if not superseded(x)]
    result.setdefault('theological_decisions', []).append({
        'issue': 'Contextual repentance reassessment',
        'chosen_reading': item['after_text'].replace('[' + item['reader_note_marker'] + ']', '')
            if len(item['after_text']) < 1500 else 'Exact reader wording is recorded in ' + PLAN_REL + '#' + item['path'],
        'alternative_readings': ['Prior wording and its rationale remain at the pinned baseline and in review history.'],
        'rationale': item['rationale'],
        'doctrine_reference': 'DOCTRINE.md: Repentance terminology (2026-10-13)'})
    if item['path'].startswith('translation_simplified/') and 'repent' in item['after_text'].lower():
        result.setdefault('retained_terms', []).append({'term': 'repent / repentance',
            'reason': 'Recognizable shared terminology, explained in its local context rather than replaced by technical reorientation language.'})
    result['status'] = 'draft'
    result['cross_check'] = {'status': 'needs_review'}
    result.pop('revision_pass', None)
    result.pop('source_audit', None)
    result['terminology_revision'].update(current_policy_id=POLICY,
        after_text_sha256=item['after_text_sha256'], independent_scholar_review=False,
        contextual_reassessment={'policy_id': POLICY, 'timestamp': timestamp, 'baseline_commit': baseline,
            'input_file_sha256': item['input_file_sha256'], 'decision': item['decision'],
            'maintainer_approval_scope': 'Reconsider each earlier English terminology change; not a claim of individual human or scholarly review.'})
    revision = {'timestamp': timestamp, 'adjudicator': 'Codex: maintainer-authorized contextual reassessment',
        'category': 'terminology', 'policy_id': POLICY, 'baseline_commit': baseline,
        'baseline_path': item['path'], 'from_sha256': item['before_text_sha256'],
        'to_sha256': item['after_text_sha256'], 'rationale': item['rationale'],
        'exact_replacement_record': PLAN_REL + '#' + item['path']}
    result.setdefault('revisions', []).append(revision)
    return result

def run(apply=False, check=False):
    plan = json.loads(PLAN.read_text())
    original = json.loads(prior.PLAN.read_text())
    names = [r['path'] for r in plan['records']]
    if len(names) != 397 or len(set(names)) != 397 or set(names) != {r['path'] for r in original['records']}:
        raise ValueError('Reassessment must cover exactly all original 397 records')
    prepared, errors, already = [], [], 0
    timestamp = datetime.now(timezone.utc).isoformat()
    for item in plan['records']:
        path = ROOT / item['path']
        raw = path.read_bytes()
        doc = prior.load(path)
        if (doc.get('terminology_revision') or {}).get('current_policy_id') == POLICY:
            errors.extend(item['path'] + ': ' + e for e in approved_errors(path, doc))
            already += 1
            continue
        if check:
            errors.append(item['path'] + ': not applied')
            continue
        if SHA(raw) != item['input_file_sha256'] or prior.digest(doc.get('source') or {}) != item['source_sha256']:
            errors.append(item['path'] + ': input/source changed since review')
            continue
        if SHA(item['after_text']) != item['after_text_sha256']:
            errors.append(item['path'] + ': plan output hash mismatch')
            continue
        new = build_record(doc, item, plan['baseline_commit'], timestamp)
        errors.extend(item['path'] + ': ' + e for e in approved_errors(path, new))
        prepared.append((path, prior.patch_top_level(raw.decode(), doc, new)))
    if errors:
        raise ValueError('\n'.join(errors))
    if apply:
        for path, raw in prepared:
            path.write_text(raw)
    return {'reviewed': len(names), 'prepared': len(prepared), 'already_applied': already,
            'written': len(prepared) if apply else 0, 'check': check}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--apply', action='store_true')
    group.add_argument('--check', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.apply, args.check)))
