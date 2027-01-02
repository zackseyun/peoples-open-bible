"""Read-only POB release receipt. No write, AWS role, dispatch, or text output."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ORIGIN = 'https://cdnbiblecarthacom.z5.web.core.windows.net/'
EDGE = 'https://bible.cartha.com/'
SITE = 'https://cartha.com/bibles/'
MAX_PAYLOAD = 48 * 1024 * 1024
MAX_MANIFEST = 32 * 1024
REVISION = re.compile('[a-f0-9]{40}')
FINGERPRINT = re.compile('[a-f0-9]{64}')


class Pending(Exception):
    """A release is not yet independently observable."""


def require(value, reason):
    if not value:
        raise ValueError(reason)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read(base, name):
    require(base in {ORIGIN, EDGE, SITE} and name in {
        'manifest.json', 'cob_preview.json', 'pob_manifest.json', 'pob_preview.json'
    }, 'Unreviewed release URL')
    uri = base + name
    limit = MAX_MANIFEST if name.endswith('manifest.json') else MAX_PAYLOAD
    req = urllib.request.Request(uri, headers={
        'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache',
        'User-Agent': 'POB-public-Azure-release-check/1',
    })
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=22) as result:
        require(result.status == 200 and result.geturl() == uri, 'Invalid origin or revision redirect')
        require(base == ORIGIN or result.headers.get('x-azure-ref'), 'Not delivered through Front Door')
        require(result.headers.get_content_type() == 'application/json', 'Unexpected CDN content type')
        size = result.headers.get('Content-Length')
        body = result.read(limit + 1)
        require(0 < len(body) <= limit and (not size or len(body) == int(size)), 'Invalid export length')
        return body


def envelope(body):
    obj = json.loads(body)
    require(type(obj) is dict and REVISION.fullmatch(str(obj.get('commit_sha', ''))), 'Invalid upstream revision')
    for k in ('version', 'compiler_revision', 'bible_url'):
        require(isinstance(obj.get(k), str) and obj[k].strip(), 'Missing release identity field: ' + k)
    for k in ('books', 'chapters', 'verses'):
        require(type(obj.get(k)) is int and obj[k]>0, 'Invalid manifest count: '+k)
    return obj


def check_body(body, meta):
    payload = json.loads(body)
    require(type(payload) is dict and isinstance(payload.get('books'), list), 'Missing books')
    counts = [0,0,0]
    seen = set()
    for book in payload['books']:
        require(isinstance(book, dict) and isinstance(book.get('name'), str) and book['name'].strip()
                and book['name'] not in seen, 'Missing or duplicate book identity')
        seen.add(book['name'])
        counts[0] += 1
        chapters = book.get('chapters')
        require(type(chapters) is list and chapters, 'Missing chapters')
        chapter_ids = set()
        for chapter in chapters:
            require(isinstance(chapter,dict) and type(chapter.get('chapter')) in (int,str)
                    and str(chapter['chapter']).strip() and str(chapter['chapter']) not in chapter_ids,
                    'Missing or duplicate chapter identity')
            chapter_ids.add(str(chapter['chapter']))
            counts[1] += 1
            verses = chapter.get('verses')
            require(type(verses) is list and verses, 'Missing verses')
            verse_ids = set()
            for verse in verses:
                require(isinstance(verse,dict) and type(verse.get('verse')) in (int,str)
                        and str(verse['verse']).strip() and str(verse['verse']) not in verse_ids,
                        'Missing or duplicate verse identity')
                require(isinstance(verse.get('text'),str) and verse['text'].strip(), 'Missing public verse payload')
                verse_ids.add(str(verse['verse']))
                counts[2] += 1
    if counts!=[meta[k] for k in ('books','chapters','verses')]:
        raise Pending('Object and manifest totals differ')
    return counts


def matches(sha, target):
    if sha == target:
        return True
    # An older concurrent push can be overtaken, never acknowledged by a
    # divergent commit. No ref fetched from any untrusted manifest.
    try:
        subprocess.run(['git','merge-base','--is-ancestor',target,sha],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=12)
        return True
    except (subprocess.SubprocessError,OSError):
        return False


def receipt(target, reader_only=False, fetch=read, accepts=matches):
    require(REVISION.fullmatch(target),'Expected full 40-character Git revision')
    raw = fetch(ORIGIN,'manifest.json')
    current = envelope(raw)
    sha = current['commit_sha']
    require(current['bible_url']=='cob_preview.json', 'Unexpected native release filename')
    require(current['version']==sha[:12]+'-'+current['compiler_revision'], 'Manifest compiler stamp mismatch')
    if not accepts(sha,target):
        raise Pending('AKS has not published the requested commit or a verified descendant')
    if raw != fetch(EDGE,'manifest.json'):
        raise Pending('Front Door metadata is stale')
    if not reader_only:
        site_raw=fetch(SITE,'pob_manifest.json')
        page=envelope(site_raw)
        require(page['bible_url']=='pob_preview.json' and FINGERPRINT.fullmatch(page['version']),
                'Invalid website release identity')
        if (page['commit_sha'] != sha or page['upstream_version'] != current['version'] or
                page['compiler_revision'] != current['compiler_revision']):
            raise Pending('Website has not yet exported the observed AKS publication')
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        native = pool.submit(fetch, ORIGIN, 'cob_preview.json')
        live = pool.submit(fetch, EDGE, 'cob_preview.json')
        web = None if reader_only else pool.submit(fetch, SITE, 'pob_preview.json')
        blob = native.result()
        if blob != live.result():
            raise Pending('Native edge and origin differ')
        size = check_body(blob,current)
        site_size = None
        if web is not None:
            export = web.result()
            if hashlib.sha256(export).hexdigest()!=page['version']:
                raise Pending('Website manifest digest differs from the current web bundle')
            site_size=check_body(export,page)
    # Do not treat a racing commit as a verified pair.
    if raw!=fetch(ORIGIN,'manifest.json') or raw!=fetch(EDGE,'manifest.json'):
        raise Pending('Publisher moved during readback')
    if not reader_only and site_raw!=fetch(SITE,'pob_manifest.json'):
        raise Pending('Web export changed during readback')
    return {'release':sha[:12], 'reader':size, 'website':site_size}


def wait(check, deadline, every, clock=time.monotonic, pause=time.sleep):
    end=clock()+deadline
    while True:
        try:
            return check()
        except (Pending, OSError) as exc:
            left=end-clock()
            if left<=0:
                raise Pending('No matching public receipt; do not replay publication') from None
            reason=str(exc) if isinstance(exc,Pending) else type(exc).__name__
            print('Pending:',reason,flush=True)
            pause(min(every,left))


def main():
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('--revision',required=True)
    args.add_argument('--reader-only',action='store_true')
    args.add_argument('--timeout',type=int,default=0)
    args.add_argument('--interval',type=int,default=60)
    p=args.parse_args()
    require(0<=p.timeout<=7500 and 15<=p.interval<=300,'Invalid polling bounds')
    result=wait(lambda:receipt(p.revision,p.reader_only),p.timeout,p.interval)
    print(json.dumps(result,sort_keys=True),flush=True)


if __name__=='__main__':
    try:
        main()
    except (Pending, ValueError, OSError,TypeError, KeyError) as exc:
        raise SystemExit('Reader receipt failed: '+(str(exc) if isinstance(exc,Pending) else type(exc).__name__)) from None
