"""The meaning pass caches its instructions explicitly and prices cache tokens."""
import unittest

from tools import pob_meaning_pass as meaning


class MeaningPassCacheTests(unittest.TestCase):
    def test_instructions_carry_the_only_breakpoint_and_caching_is_explicit(self):
        body = meaning.request_body('INSTRUCTIONS', 'PASSAGE', effort='high', tier='flex')
        system, user = body['messages']
        self.assertEqual(system['role'], 'system')
        self.assertEqual(system['content'], [{'type': 'text', 'text': 'INSTRUCTIONS',
                                              'prompt_cache_breakpoint': {'mode': 'explicit'}}])
        self.assertEqual(user, {'role': 'user', 'content': 'PASSAGE'})
        self.assertEqual(body['prompt_cache_options'], {'mode': 'explicit'})
        self.assertEqual(body['service_tier'], 'flex')
        self.assertEqual(body['reasoning_effort'], 'high')
        self.assertNotIn('service_tier', meaning.request_body('I', 'P', effort='high', tier='default'))

    def test_every_passage_shares_the_cached_prefix(self):
        first = meaning.request_body('INSTRUCTIONS', 'Genesis 1', effort='high', tier='flex')
        second = meaning.request_body('INSTRUCTIONS', 'Genesis 2', effort='high', tier='flex')
        self.assertEqual(first['messages'][0], second['messages'][0])
        self.assertEqual(first['response_format'], second['response_format'])

    def test_cost_prices_cache_writes_and_reads(self):
        usage = {'prompt_tokens': 1_000_000, 'completion_tokens': 0,
                 'prompt_tokens_details': {'cached_tokens': 400_000, 'cache_write_tokens': 100_000}}
        flex = meaning.PRICES['flex']
        expected = 500_000 * flex['input'] + 400_000 * flex['cached'] + 100_000 * flex['cache_write']
        self.assertAlmostEqual(meaning.usage_cost(usage, 'flex'), expected / 1e6)


if __name__ == '__main__':
    unittest.main()
