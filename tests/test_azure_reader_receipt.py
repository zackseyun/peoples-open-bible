"""Synthetic release-shape tests only: no upstream corpus, network or publication."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

import yaml

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "tools"))
import verify_azure_reader_receipt as release


def dump(value):
    return json.dumps(value, separators=(',', ':')).encode()


A, B = 'a'*40, 'b'*40
ORIGIN, EDGE, WEB = release.ORIGIN, release.EDGE, release.SITE
MANIFEST, NATIVE = 'manifest.json','cob_preview.json'
W_MANIFEST, W_DATA = 'pob_manifest.json','pob_preview.json'


class AzurePublisher(unittest.TestCase):
    def setUp(self):
        # Fixture text is not from the translation or an external host.
        direct = {'books':[{'name':'demo','chapters':[{'chapter':1,'verses':[{'verse':1,'text':'example'}]}]}]}
        site = copy.deepcopy(direct)
        site['books'][0]['chapters'][0]['verses'].append({'verse':2,'text':'web example'})
        canonical = dict(commit_sha=A,version=A[:12]+'-demo',compiler_revision='demo',
                         books=1,chapters=1,verses=1,bible_url=NATIVE)
        web = dict(canonical,upstream_version=canonical['version'],bible_url=W_DATA,verses=2,
                   version=hashlib.sha256(dump(site)).hexdigest())
        self.entries={(base,n):value for base in (ORIGIN,EDGE)
                      for n,value in [(MANIFEST,dump(canonical)),(NATIVE,dump(direct))]}
        self.entries.update({(WEB,W_MANIFEST):dump(web),(WEB,W_DATA):dump(site)})

    def proof(self, **kw):
        return release.receipt(A,fetch=lambda b,n:self.entries[(b,n)],**kw)

    def test_source_and_checked_site_have_distinct_shapes(self):
        self.assertEqual(self.proof(),{'reader':[1,1,1],'website':[1,1,2],'release':A[:12]})

    def test_earlier_or_unrelated_and_descendant(self):
        with self.assertRaises(release.Pending):
            release.receipt(B,fetch=lambda b,n:self.entries[(b,n)],accepts=lambda x,y:False)
        self.assertTrue(release.receipt(B,fetch=lambda b,n:self.entries[(b,n)],
                        accepts=lambda x,y:(x,y)==(A,B))['reader'])

    def test_rotate_during_proof(self):
        def get(base,key):
            v=self.entries[(base,key)]
            if (base,key)==(ORIGIN,MANIFEST):
                self.entries[(base,key)]=b'changed'
            return v
        with self.assertRaisesRegex(release.Pending,'during'):
            release.receipt(A,fetch=get)

    def test_both_public_documents_must_be_observed(self):
        for target,newdata in [((EDGE,NATIVE),b'not deployed'),((EDGE,MANIFEST),b'older'),
                               ((WEB,W_DATA),b'other')]:
            with self.subTest(target=target[1]):
                value=self.entries[target]
                self.entries[target]=newdata
                with self.assertRaises(release.Pending):self.proof()
                self.entries[target]=value

    def test_web_binding_is_not_only_commit(self):
        for field,new in [('commit_sha',B),('upstream_version','other'),('compiler_revision','updated'),
                          ('chapters',3),('books',11),('verses',14),('version','b'*64)]:
            with self.subTest(field=field):
                key=(WEB,W_MANIFEST)
                before=self.entries[key]
                self.entries[key]=dump({**json.loads(before),field:new})
                with self.assertRaises(release.Pending):self.proof()
                self.entries[key]=before

    def test_malformed_or_misdirected_fails_closed(self):
        for field,v in [('books',False),('verses',0),('chapters',-1),('bible_url','//another-host/file.json'),
                        ('compiler_revision','changed'),('commit_sha','HEAD')]:
            with self.subTest(field=field):
                key=(ORIGIN,MANIFEST)
                before=self.entries[key]
                self.entries[key]=dump({**json.loads(before),field:v})
                with self.assertRaises(ValueError): self.proof()
                self.entries[key]=before

    def test_no_reader_rows_may_be_duplicated(self):
        data=json.loads(self.entries[(ORIGIN,NATIVE)])
        data['books']*=2
        for url in [ORIGIN,EDGE]:self.entries[(url,NATIVE)]=dump(data)
        with self.assertRaisesRegex(ValueError,'duplicate'):self.proof()

    def test_reader_only_avoids_website_and_never_claims_it(self):
        del self.entries[(WEB,W_MANIFEST)],self.entries[(WEB,W_DATA)]
        self.assertIsNone(self.proof(reader_only=True)['website'])

    def test_zero_observation_wait_and_bounded_delivery_retry(self):
        times=[0];sleeps=[]
        def tick(n):sleeps.append(n);times[0]+=n
        self.assertEqual(release.wait(lambda:42,600,60,lambda:times[0],tick),42)
        self.assertFalse(sleeps)
        def missing():raise release.Pending('not current')
        with self.assertRaisesRegex(release.Pending,'receipt'):
            release.wait(missing,61,60,lambda:times[0],tick)
        self.assertEqual(sleeps,[60,1])

    def test_cannot_dispatch_or_get_cloud_access(self):
        path=BASE/'.github/workflows/publish-pob.yml'
        flow=yaml.safe_load(path.read_bytes())
        self.assertEqual(flow['permissions'],{'contents':'read'})
        self.assertEqual(flow['concurrency'],{'group':'publish-pob','cancel-in-progress':False})
        stages=flow['jobs']['publish']['steps']
        for tool in ('tools/extra_texts/validate_catalog.py --all','tools/lint_psalm_numbering.py --strict',
                     'tools/validate_reader_corpus.py --quiet --malformed-yaml error'):
            self.assertIn(tool, ' '.join(s.get('run','') for s in stages))
        self.assertEqual(stages[0]['with']['persist-credentials'],False)
        self.assertNotIn('env',flow)
        for file in (path,BASE/'scripts/publish_pob.sh',BASE/'scripts/trigger_website_pob_sync.sh',
                     BASE/'tools/verify_azure_reader_receipt.py'):
            self.assertNotRegex(file.read_text().lower(),r'(?m)\baws\s+(?:lambda|s3|codebuild|sts)|aws-actions/|secrets\.|id-token:|boto3|[.]amazonaws[.]com|repository_dispatch')
        for file in ('publish_pob.sh','trigger_website_pob_sync.sh'):
            for command in (['--timeout','0','--revision',B],['--reader-only'],['--timeout','-5'],['--force']):
                p=subprocess.run(['bash','scripts/'+file,*command],cwd=BASE,env={'PATH':'/usr/bin:/bin','TARGET_SHA':A},
                                 capture_output=True,timeout=3)
                self.assertEqual(p.returncode,2)
