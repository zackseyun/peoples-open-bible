#!/usr/bin/env python3
"""Meaning-first POB retranslation pass on Azure GPT-6.1 Sol.

Each request translates one passage (a chapter, or a slice of a long chapter).
The model sees the whole chapter for context and, for every verse it
translates, the source text, the current POB wording and footnotes, the
lexical/theological decisions, the full revision history (MAINTAINER edits
flagged).

Outputs land under $POB_MEANING_STATE/<run>/ (default ~/pob-meaning-state, outside the checkout). Nothing here edits
translation/; `apply` is a separate, explicit step.

  python3 tools/pob_meaning_pass.py translate --run pilot-v1 \
      --passage nt/john/1:1-18 --passage ot/psalms/23
  python3 tools/pob_meaning_pass.py translate --run full-v1 --book romans
  python3 tools/pob_meaning_pass.py report --run pilot-v1
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRANSLATION = ROOT / "translation"
# Outputs live outside the checkout by default: sparse-checkout changes delete
# ignored files in folders outside the cone, which once wiped a full run.
STATE = pathlib.Path(os.environ.get("POB_MEANING_STATE", str(pathlib.Path.home() / "pob-meaning-state"))).expanduser()
PROMPT_ID = os.environ.get("POB_MEANING_PROMPT", "pob_meaning_first_v4")
PROMPT_PATH = ROOT / "tools" / "prompts" / f"{PROMPT_ID}.md"

AZURE_ACCOUNT = os.environ.get("POB_AOAI_ACCOUNT", "cartha-aoai-truth-1c9177c8")
AZURE_RG = os.environ.get("POB_AOAI_RG", "rg-cartha-truth-openai")
DEFAULT_DEPLOYMENT = os.environ.get("POB_MEANING_DEPLOYMENT", "pob-meaning-gpt-6-1-sol")
API_VERSION = "2025-04-01-preview"

# USD per 1M tokens, Azure retail list price for gpt-6.1-sol, Global, short context.
PRICES = {
    "default": {"input": 2.0, "cached": 0.10, "cache_write": 2.5, "output": 10.0},
    "flex": {"input": 1.0, "cached": 0.05, "cache_write": 1.25, "output": 5.0},
}

MAX_VERSES_PER_REQUEST = 22
MAX_RECORD_CHARS_PER_REQUEST = 70_000

FOOTNOTE_REASONS = [
    "literal_wording",
    "alternative_meaning",
    "textual_variant",
    "cultural_background",
    "cross_reference",
    "name_or_term",
]

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["passage_note", "verses"],
    "properties": {
        "passage_note": {"type": "string"},
        "verses": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "id",
                    "meaning",
                    "text",
                    "footnotes",
                    "meaning_decisions",
                    "history_weighed",
                    "change_level",
                    "confidence",
                ],
                "properties": {
                    "id": {"type": "string"},
                    "meaning": {"type": "string"},
                    "text": {"type": "string"},
                    "footnotes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["marker", "text", "reason"],
                            "properties": {
                                "marker": {"type": "string"},
                                "text": {"type": "string"},
                                "reason": {"type": "string", "enum": FOOTNOTE_REASONS},
                            },
                        },
                    },
                    "meaning_decisions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["source_phrase", "prior_rendering", "new_rendering", "rationale"],
                            "properties": {
                                "source_phrase": {"type": "string"},
                                "prior_rendering": {"type": "string"},
                                "new_rendering": {"type": "string"},
                                "rationale": {"type": "string"},
                            },
                        },
                    },
                    "history_weighed": {"type": "string"},
                    "change_level": {"type": "string", "enum": ["kept", "refined", "retranslated"]},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                },
            },
        },
    },
}

MARKER_RE = re.compile(r"\[([a-z]{1,2})\]")
_print_lock = threading.Lock()


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clip(text: Any, limit: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


PUNCT_BEFORE_MARKER_RE = re.compile(r"([.,;:!?\u201d\u2019\"')]+)((?:\[[a-z]{1,2}\])+)")


def normalize_text(text: str) -> str:
    """Single line, markers before trailing punctuation ("God[a]," not "God,[a]")."""
    text = re.sub(r"\u2014[ \t]*\n\s*", "\u2014", text or "")
    text = " ".join(text.split())
    return PUNCT_BEFORE_MARKER_RE.sub(lambda m: m.group(2) + m.group(1), text)


def strip_markers(text: str) -> str:
    return re.sub(r"\s+([,.;:!?])", r"\1", MARKER_RE.sub("", text or "")).strip()


# --------------------------------------------------------------------------
# Corpus discovery
# --------------------------------------------------------------------------

def book_dir(spec: str) -> pathlib.Path:
    """Accept 'nt/john', 'john', or a path under translation/."""
    spec = spec.strip("/")
    direct = TRANSLATION / spec
    if direct.is_dir():
        return direct
    hits = [p for p in TRANSLATION.glob(f"*/{spec}") if p.is_dir()]
    if len(hits) != 1:
        raise SystemExit(f"cannot resolve book {spec!r}: {hits}")
    return hits[0]


def chapter_files(bdir: pathlib.Path, chapter: int) -> list[pathlib.Path]:
    cdir = bdir / f"{chapter:03d}"
    if not cdir.is_dir():
        raise SystemExit(f"no chapter dir {cdir}")
    return sorted(p for p in cdir.glob("[0-9][0-9][0-9].yaml"))


def book_chapters(bdir: pathlib.Path) -> list[int]:
    return sorted(int(p.name) for p in bdir.iterdir() if p.is_dir() and p.name.isdigit())


def verse_num(path: pathlib.Path) -> int:
    return int(path.stem)


def load_yaml(path: pathlib.Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


# --------------------------------------------------------------------------
# Context building
# --------------------------------------------------------------------------

def revision_weight(rev: dict[str, Any]) -> str:
    adj = str(rev.get("adjudicator") or "").lower()
    cat = str(rev.get("category") or "").lower()
    if "maintainer" in adj:
        return "MAINTAINER"
    if any(k in adj for k in ("marker", "anchor", "cleanup")) or "footnote" in cat:
        return "formatting"
    if "realignment" in adj or "regression" in adj or "revert" in str(rev.get("rationale") or "")[:120].lower():
        return "automated-policy-revert"
    return "automated-review"


def compact_history(record: dict[str, Any]) -> tuple[list[dict[str, Any]], str, bool]:
    revs = record.get("revisions") or []
    history: list[dict[str, Any]] = []
    has_maintainer = False
    first_text = ""
    for rev in revs:
        if not isinstance(rev, dict):
            continue
        frm = str(rev.get("from") or "")
        to = str(rev.get("to") or "")
        if not first_text and frm:
            first_text = frm
        weight = revision_weight(rev)
        has_maintainer |= weight == "MAINTAINER"
        changed = strip_markers(frm) != strip_markers(to)
        if weight == "formatting" and not changed:
            continue
        entry: dict[str, Any] = {
            "date": str(rev.get("timestamp") or "")[:10],
            "weight": weight,
            "by": rev.get("adjudicator"),
            "category": rev.get("category"),
        }
        if changed:
            entry["from"] = strip_markers(frm)
            entry["to"] = strip_markers(to)
        else:
            entry["note"] = "no text change was recorded for this pass"
        if rev.get("rationale"):
            entry["rationale"] = clip(rev["rationale"], 600)
        history.append(entry)
    return history, first_text, has_maintainer



def verse_context(path: pathlib.Path) -> dict[str, Any]:
    rec = load_yaml(path)
    tr = rec.get("translation") or {}
    history, first_text, has_maintainer = compact_history(rec)
    lexical = []
    for item in rec.get("lexical_decisions") or []:
        if not isinstance(item, dict):
            continue
        lexical.append({
            "source": item.get("source_word"),
            "chosen": item.get("chosen"),
            "alternatives": item.get("alternatives") or [],
            "rationale": clip(item.get("rationale"), 350),
        })
    theological = []
    for item in rec.get("theological_decisions") or []:
        if not isinstance(item, dict):
            continue
        theological.append({
            "issue": item.get("issue"),
            "chosen": item.get("chosen_reading"),
            "alternatives": item.get("alternative_readings") or [],
            "rationale": clip(item.get("rationale"), 450),
        })
    src = rec.get("source") or {}
    source: dict[str, Any] = {"edition": src.get("edition"), "text": src.get("text")}
    # Extra-canonical records (1 Enoch) carry notes on unclear, damaged or
    # disputed readings. Canonical records have none, so their context is unchanged.
    if src.get("note"):
        source["reading_note"] = clip(src["note"], 700)
    if src.get("confidence"):
        source["reading_confidence"] = src["confidence"]
    uncertain = [
        {k: clip(u.get(k), 300) for k in ("token", "location", "issue", "treatment") if u.get(k)}
        for u in (src.get("transcription_uncertainties") or []) + (src.get("uncertainties") or [])
        if isinstance(u, dict)
    ]
    if uncertain:
        source["uncertain_readings"] = uncertain
    ctx: dict[str, Any] = {
        "id": rec.get("id"),
        "reference": rec.get("reference"),
        "source": {k: v for k, v in source.items() if v},
        "current_pob": {
            "text": tr.get("text"),
            "footnotes": [
                {"marker": f.get("marker"), "text": clip(f.get("text"), 400)}
                for f in (tr.get("footnotes") or []) if isinstance(f, dict)
            ],
        },
        "first_recorded_text": strip_markers(first_text) if first_text else None,
        "revision_history": history,
        "has_maintainer_revision": has_maintainer,
        "lexical_decisions": lexical,
        "theological_decisions": theological,
    }
    return {k: v for k, v in ctx.items() if v not in (None, [], "")}


def chapter_text(files: list[pathlib.Path]) -> str:
    lines = []
    for p in files:
        rec = load_yaml(p)
        lines.append(f"{verse_num(p)} {strip_markers((rec.get('translation') or {}).get('text') or '')}")
    return "\n".join(lines)


def split_requests(targets: list[pathlib.Path], contexts: dict[pathlib.Path, dict[str, Any]]) -> list[list[pathlib.Path]]:
    total_chars = sum(len(json.dumps(contexts[p], ensure_ascii=False)) for p in targets)
    n = max(1, -(-len(targets) // MAX_VERSES_PER_REQUEST), -(-total_chars // MAX_RECORD_CHARS_PER_REQUEST))
    size = -(-len(targets) // n)
    return [targets[i:i + size] for i in range(0, len(targets), size)]


def build_user_message(book_label: str, chapter: int, chap_text: str, verse_ctxs: list[dict[str, Any]]) -> str:
    ids = [v["id"] for v in verse_ctxs]
    return (
        f"# Passage: {book_label} chapter {chapter}\n\n"
        f"## The whole chapter in the current POB wording (for context)\n\n{chap_text}\n\n"
        f"## Verses to translate now ({len(ids)}): {', '.join(ids)}\n\n"
        "Each record below holds the source text, the current POB wording and footnotes, the first recorded "
        "draft, the full revision history (weight MAINTAINER = human editorial decision), the lexical and "
        "theological decisions.\n\n"
        "```json\n" + json.dumps(verse_ctxs, ensure_ascii=False, indent=1) + "\n```\n\n"
        f"Translate exactly these {len(ids)} verses, in order, using their exact ids."
    )


# --------------------------------------------------------------------------
# Azure
# --------------------------------------------------------------------------

_azure_lock = threading.Lock()


def azure_credentials() -> tuple[str, str]:
    with _azure_lock:
        if not os.environ.get("POB_AOAI_KEY"):
            key = subprocess.check_output(
                ["az", "cognitiveservices", "account", "keys", "list", "-g", AZURE_RG, "-n", AZURE_ACCOUNT,
                 "--query", "key1", "-o", "tsv"], text=True).strip()
            endpoint = subprocess.check_output(
                ["az", "cognitiveservices", "account", "show", "-g", AZURE_RG, "-n", AZURE_ACCOUNT,
                 "--query", "properties.endpoint", "-o", "tsv"], text=True).strip()
            os.environ["POB_AOAI_KEY"] = key
            os.environ["POB_AOAI_ENDPOINT"] = endpoint
        return os.environ["POB_AOAI_ENDPOINT"].rstrip("/"), os.environ["POB_AOAI_KEY"]


def request_body(system: str, user: str, *, effort: str, tier: str) -> dict[str, Any]:
    """Every request in a run sends the same instructions, schema, effort and tier.

    GPT-6.1 Sol bills a cache write at 1.25x the input price and a cache read at 0.05x. Left implicit,
    Azure writes each whole prompt and no later request reads it, because every passage
    differs. So caching is explicit, with one breakpoint after the instructions: they
    are written once and read back by every later request, and the passage bills at the
    plain input rate. A prefix shorter than 1,024 tokens is simply not cached.
    """
    body: dict[str, Any] = {
        "messages": [
            {"role": "system", "content": [
                {"type": "text", "text": system, "prompt_cache_breakpoint": {"mode": "explicit"}}]},
            {"role": "user", "content": user},
        ],
        "prompt_cache_options": {"mode": "explicit"},
        "max_completion_tokens": 64000,
        "reasoning_effort": effort,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "pob_meaning_passage", "strict": True, "schema": OUTPUT_SCHEMA},
        },
    }
    if tier == "flex":
        body["service_tier"] = "flex"
    return body


def call_model(system: str, user: str, *, deployment: str, effort: str, tier: str) -> dict[str, Any]:
    endpoint, key = azure_credentials()
    url = f"{endpoint}/openai/deployments/{deployment}/chat/completions?api-version={API_VERSION}"
    data = json.dumps(request_body(system, user, effort=effort, tier=tier)).encode("utf-8")
    delay = 10.0
    for attempt in range(8):
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=3600) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:6000]
            if exc.code in (408, 429, 500, 502, 503, 504) and attempt < 7:
                wait = float(exc.headers.get("retry-after") or delay) + random.uniform(0, 3)
                log(f"  http {exc.code}; retry in {wait:.0f}s")
                time.sleep(wait)
                delay = min(delay * 2, 240)
                continue
            raise RuntimeError(f"Azure HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt < 7:
                log(f"  network error {exc}; retry in {delay:.0f}s")
                time.sleep(delay)
                delay = min(delay * 2, 240)
                continue
            raise
    raise RuntimeError("unreachable")


def usage_cost(usage: dict[str, Any], tier: str) -> float:
    p = PRICES["flex" if tier == "flex" else "default"]
    prompt = int(usage.get("prompt_tokens") or 0)
    details = usage.get("prompt_tokens_details") or {}
    cached = int(details.get("cached_tokens") or 0)
    written = int(details.get("cache_write_tokens") or 0)
    plain = max(0, prompt - cached - written)
    out = int(usage.get("completion_tokens") or 0)
    return (plain * p["input"] + cached * p["cached"] + written * p["cache_write"] + out * p["output"]) / 1e6


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def validate_verse(v: dict[str, Any]) -> list[str]:
    v["text"] = normalize_text(v.get("text") or "")
    for note in v.get("footnotes") or []:
        # The model sometimes writes the note's marker as "[a]" instead of "a".
        note["marker"] = str(note.get("marker") or "").strip().strip("[]")
    problems = []
    text = (v.get("text") or "").strip()
    if not text:
        problems.append("empty text")
    markers = MARKER_RE.findall(text)
    notes = [f.get("marker") for f in v.get("footnotes") or []]
    if len(set(markers)) != len(markers):
        problems.append(f"duplicate markers {markers}")
    if sorted(set(markers)) != sorted(set(notes)):
        problems.append(f"markers {markers} != footnotes {notes}")
    expected = [chr(ord("a") + i) for i in range(len(markers))]
    if markers and markers != expected:
        problems.append(f"markers not lettered in order: {markers}")
    if len(notes) > 3:
        problems.append(f"{len(notes)} footnotes > 3")
    return problems


# --------------------------------------------------------------------------
# translate
# --------------------------------------------------------------------------

def parse_passage(spec: str) -> tuple[pathlib.Path, int, int | None, int | None]:
    m = re.fullmatch(r"(.+?)/(\d+)(?::(\d+)(?:-(\d+))?)?", spec.strip())
    if not m:
        raise SystemExit(f"bad passage {spec!r}; use book/chapter[:v1-v2]")
    bdir = book_dir(m.group(1))
    first = int(m.group(3)) if m.group(3) else None
    last = int(m.group(4)) if m.group(4) else first
    return bdir, int(m.group(2)), first, last


def plan_jobs(args: argparse.Namespace) -> list[dict[str, Any]]:
    units: list[tuple[pathlib.Path, int, int | None, int | None]] = []
    for spec in args.passage or []:
        units.append(parse_passage(spec))
    for b in args.book or []:
        bdir = book_dir(b)
        for ch in book_chapters(bdir):
            units.append((bdir, ch, None, None))
    jobs = []
    for bdir, ch, first, last in units:
        files = chapter_files(bdir, ch)
        targets = [p for p in files if (first is None or first <= verse_num(p) <= (last or first))]
        if not targets:
            continue
        contexts = {p: verse_context(p) for p in targets}
        chap = chapter_text(files)
        label = load_yaml(files[0]).get("reference", "").rsplit(" ", 1)[0] or bdir.name
        for group in split_requests(targets, contexts):
            rel_book = bdir.relative_to(TRANSLATION)
            out = STATE / args.run / rel_book / f"{ch:03d}_{verse_num(group[0]):03d}-{verse_num(group[-1]):03d}.json"
            jobs.append({
                "out": out,
                "label": label,
                "chapter": ch,
                "files": group,
                "contexts": [contexts[p] for p in group],
                "chapter_text": chap,
            })
    return jobs


def job_complete(out: pathlib.Path, retry_filtered: bool = False) -> bool:
    """A finished output with every verse present; partial outputs get redone."""
    if not out.exists():
        return False
    try:
        res = json.loads(out.read_text())
    except (OSError, json.JSONDecodeError):
        return False
    return not res.get("missing") and not (retry_filtered and res.get("content_filtered"))


def filter_categories(results: Any) -> str:
    """Names of the content-filter categories Azure marked filtered."""
    if not isinstance(results, dict):
        return ""
    return ",".join(sorted(k for k, v in results.items() if isinstance(v, dict) and v.get("filtered")))


def error_filter_categories(message: str) -> str:
    """Pull filtered category names out of a content_filter 400 error body."""
    try:
        body = json.loads(message.split(": ", 1)[1])
        inner = body["error"].get("innererror", {}).get("content_filter_result")
        return filter_categories(inner)
    except (IndexError, KeyError, ValueError, AttributeError, TypeError):
        return ""


def run_job(job: dict[str, Any], args: argparse.Namespace, system: str, prompt_sha: str) -> dict[str, Any]:
    out: pathlib.Path = job["out"]
    retry_filtered = getattr(args, "retry_filtered", False)
    if job_complete(out, retry_filtered) and not args.force:
        return json.loads(out.read_text())
    ctxs = job["contexts"]
    want = [c["id"] for c in ctxs]
    started = time.time()
    responses: list[dict[str, Any]] = []
    got: dict[str, dict[str, Any]] = {}
    passage_note = ""
    if out.exists() and not args.force:
        # Keep the verses an earlier attempt already got; redo only the rest.
        try:
            prev = json.loads(out.read_text())
            got = {v["id"]: v for v in prev.get("verses") or [] if v.get("id") in want}
            responses = list(prev.get("requests") or [])
            passage_note = prev.get("passage_note") or ""
        except (OSError, json.JSONDecodeError):
            pass
    pending = [c for c in ctxs if c["id"] not in got]
    user = build_user_message(job["label"], job["chapter"], job["chapter_text"], pending)
    filtered: list[str] = []
    blocked = False

    filter_detail: dict[str, str] = {}

    def record(resp: dict[str, Any]) -> None:
        choice = resp["choices"][0]
        entry = {"usage": resp.get("usage"), "model": resp.get("model"),
                 "service_tier": resp.get("service_tier"),
                 "finish_reason": choice.get("finish_reason")}
        if choice.get("finish_reason") == "content_filter":
            entry["filter"] = filter_categories(choice.get("content_filter_results"))
        responses.append(entry)

    for attempt in range(3):
        try:
            resp = call_model(system, user, deployment=args.deployment, effort=args.effort, tier=args.tier)
        except RuntimeError as exc:
            if "content_filter" not in str(exc):
                raise
            blocked = True
            break
        record(resp)
        content = resp["choices"][0]["message"].get("content") or "{}"
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            reason = resp["choices"][0].get("finish_reason")
            log(f"  {out.name}: unparseable response (finish_reason={reason}, {len(content)} chars): {exc}")
            if reason == "content_filter":
                # The output filter cut the reply off; long passages trip it again
                # and again, so go straight to one verse at a time.
                blocked = True
                break
            continue
        passage_note = passage_note or parsed.get("passage_note", "")
        for v in parsed.get("verses") or []:
            if v.get("id") in want and v.get("id") not in got and not validate_verse(v):
                got[v["id"]] = v
        pending = [c for c in ctxs if c["id"] not in got]
        if not pending:
            break
        bad = {v.get("id"): validate_verse(v) for v in parsed.get("verses") or [] if v.get("id") in want and validate_verse(v)}
        log(f"  {out.name}: retry {len(pending)} verse(s) {bad or ''}")
        user = build_user_message(job["label"], job["chapter"], job["chapter_text"], pending)
    if blocked and pending:
        # Azure's prompt filter tripped on the passage. Retry each verse alone with
        # only its neighbours as context; record verses that are still blocked.
        log(f"  {out.name}: content filter; retrying {len(pending)} verse(s) one at a time")
        last_filter = ""
        for c in list(pending):
            num = int(str(c["id"]).rsplit(".", 1)[1])
            window = "\n".join(
                line for line in job["chapter_text"].splitlines()
                if line.split(" ", 1)[0].isdigit() and abs(int(line.split(" ", 1)[0]) - num) <= 3)
            single = build_user_message(job["label"], job["chapter"], window, [c])
            for _ in range(2):
                try:
                    resp = call_model(system, single, deployment=args.deployment, effort=args.effort, tier=args.tier)
                except RuntimeError as exc:
                    if "content_filter" not in str(exc):
                        raise
                    filter_detail[c["id"]] = "prompt: " + error_filter_categories(str(exc))
                    break
                record(resp)
                try:
                    parsed = json.loads(resp["choices"][0]["message"].get("content") or "{}")
                except json.JSONDecodeError:
                    if resp["choices"][0].get("finish_reason") == "content_filter":
                        filter_detail[c["id"]] = "output: " + responses[-1].get("filter", "")
                    continue
                passage_note = passage_note or parsed.get("passage_note", "")
                for v in parsed.get("verses") or []:
                    if v.get("id") == c["id"] and not validate_verse(v):
                        got[c["id"]] = v
                if c["id"] in got:
                    filter_detail.pop(c["id"], None)
                    break
            if c["id"] not in got and c["id"] in filter_detail:
                filtered.append(c["id"])
        pending = [c for c in ctxs if c["id"] not in got and c["id"] not in filtered]
    usage_total = sum(usage_cost(r["usage"] or {}, args.tier) for r in responses)
    result = {
        "run": args.run,
        "prompt_id": PROMPT_ID,
        "prompt_sha256": prompt_sha,
        "deployment": args.deployment,
        "model": responses[-1].get("model") if responses else None,
        "reasoning_effort": args.effort,
        "service_tier": args.tier,
        "timestamp": utc_now(),
        "seconds": round(time.time() - started, 1),
        "requests": responses,
        "estimated_cost_usd": round(usage_total, 4),
        "passage_note": passage_note,
        "paths": [str(p.relative_to(ROOT)) for p in job["files"]],
        "verses": [got[i] for i in want if i in got],
        "missing": [c["id"] for c in pending],
        "content_filtered": filtered,
        "content_filter_detail": {i: filter_detail[i] for i in filtered if i in filter_detail},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    tmp.replace(out)
    return result


def cmd_translate(args: argparse.Namespace) -> int:
    system = PROMPT_PATH.read_text(encoding="utf-8")
    prompt_sha = sha256(system)
    jobs = plan_jobs(args)
    todo = [j for j in jobs if args.force or not job_complete(j["out"], args.retry_filtered)]
    log(f"run={args.run} jobs={len(jobs)} todo={len(todo)} verses={sum(len(j['files']) for j in todo)} "
        f"deployment={args.deployment} effort={args.effort} tier={args.tier}")
    if args.dry_run:
        for j in todo:
            chars = len(build_user_message(j["label"], j["chapter"], j["chapter_text"], j["contexts"]))
            log(f"  {j['out'].relative_to(STATE)}  verses={len(j['files'])}  ~{chars // 3} tokens in")
        return 0
    spent = 0.0
    failures = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(run_job, j, args, system, prompt_sha): j for j in todo}
        for fut in concurrent.futures.as_completed(futs):
            j = futs[fut]
            try:
                r = fut.result()
                spent += r.get("estimated_cost_usd") or 0
                log(f"ok {j['out'].relative_to(STATE)} verses={len(r['verses'])} missing={len(r['missing'])} "
                    f"${r.get('estimated_cost_usd')} {r.get('seconds')}s  total=${spent:.2f}")
            except Exception as exc:  # keep going; rerun picks up failures
                failures += 1
                log(f"FAIL {j['out'].relative_to(STATE)}: {exc}")
            if args.budget and spent > args.budget:
                log(f"budget ${args.budget} reached; stopping new work")
                for f in futs:
                    f.cancel()
                break
    log(f"done: spent ~${spent:.2f}, failures={failures}")
    return 1 if failures else 0


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------

def cmd_report(args: argparse.Namespace) -> int:
    run_dir = STATE / args.run
    rows = []
    totals = {"cost": 0.0, "verses": 0, "kept": 0, "refined": 0, "retranslated": 0, "missing": 0,
              "content_filtered": 0}
    filtered_ids: list[str] = []
    for f in sorted(run_dir.rglob("*.json")):
        if "bundles" in f.relative_to(run_dir).parts:
            continue
        res = json.loads(f.read_text())
        totals["cost"] += res.get("estimated_cost_usd") or 0
        totals["missing"] += len(res.get("missing") or [])
        totals["content_filtered"] += len(res.get("content_filtered") or [])
        filtered_ids += res.get("content_filtered") or []
        by_id = {v["id"]: v for v in res.get("verses") or []}
        for rel in res.get("paths") or []:
            rec = load_yaml(ROOT / rel)
            new = by_id.get(rec.get("id"))
            if not new:
                continue
            new["problems"] = validate_verse(new)
            history, _, has_maint = compact_history(rec)
            tr = rec.get("translation") or {}
            totals["verses"] += 1
            totals[new["change_level"]] += 1
            rows.append({
                "id": rec.get("id"),
                "reference": rec.get("reference"),
                "chunk": str(f.relative_to(run_dir)),
                "passage_note": res.get("passage_note"),
                "source": (rec.get("source") or {}).get("text"),
                "current": {"text": tr.get("text"), "footnotes": [
                    {"marker": x.get("marker"), "text": x.get("text")} for x in tr.get("footnotes") or []]},
                "revisions": len(rec.get("revisions") or []),
                "has_maintainer_revision": has_maint,
                "new": new,
            })
    out = run_dir.parent / f"{args.run}-report.json"
    out.write_text(json.dumps({"run": args.run, "totals": totals, "content_filtered": filtered_ids, "rows": rows},
                              ensure_ascii=False, indent=1))
    print(json.dumps(totals, indent=1))
    print(out)
    return 0


# --------------------------------------------------------------------------
# apply
# --------------------------------------------------------------------------

# verse.schema.json allows only these footnote reasons.
SCHEMA_REASON = {
    "literal_wording": "lexical_alternative",
    "alternative_meaning": "alternative_reading",
    "textual_variant": "textual_variant",
    "cultural_background": "cultural_note",
    "cross_reference": "cross_reference",
    "name_or_term": "lexical_alternative",
}


def cmd_apply(args: argparse.Namespace) -> int:
    run_dir = STATE / args.run
    changed = skipped = held = 0
    hold: set[str] = set()
    if getattr(args, "hold", None):
        hold = {ln.split("#")[0].strip() for ln in pathlib.Path(args.hold).read_text().splitlines()} - {""}
    for f in sorted(run_dir.rglob("*.json")):
        if "bundles" in f.relative_to(run_dir).parts:
            continue
        res = json.loads(f.read_text())
        by_id = {v["id"]: v for v in res.get("verses") or []}
        for rel in res.get("paths") or []:
            if rel in hold:
                held += 1
                continue
            path = ROOT / rel
            rec = load_yaml(path)
            new = by_id.get(rec.get("id"))
            if not new or validate_verse(new):
                skipped += 1
                continue
            tr = rec.setdefault("translation", {})
            old_text = tr.get("text") or ""
            if (rec.get("meaning_pass") or {}).get("run") == args.run:
                skipped += 1
                continue
            old_notes = [(x.get("marker"), (x.get("text") or "").strip()) for x in tr.get("footnotes") or []]
            tr["text"] = new["text"].strip()
            tr["philosophy"] = "dynamic"
            footnotes = [{"marker": n["marker"], "text": n["text"].strip(), "reason": SCHEMA_REASON[n["reason"]]}
                         for n in new.get("footnotes") or []]
            if footnotes:
                tr["footnotes"] = footnotes
            else:
                tr.pop("footnotes", None)
            # A verse the pass reviewed but left word-for-word unchanged gets the
            # meaning_pass record only, not an empty revision.
            if tr["text"] != old_text.strip() or [(n["marker"], n["text"]) for n in footnotes] != old_notes:
                rec.setdefault("revisions", []).append({
                    "timestamp": res["timestamp"],
                    # Verses Azure's content filter blocked may be translated by another
                    # model under the same prompt; record which one wrote them.
                    "adjudicator": res.get("adjudicator") or (
                        "claude-opus-5-5-meaning-pass"
                        if str(res.get("model") or "").startswith("claude") else "gpt-6.1-sol-meaning-pass"),
                    "reviewer_model": res.get("model"),
                    "category": "meaning_retranslation",
                    "from": old_text,
                    "to": tr["text"],
                    "rationale": new.get("history_weighed") or "",
                })
            rec["meaning_pass"] = {
                "run": args.run,
                "model": res.get("model"),
                "deployment": res.get("deployment"),
                "prompt_id": res.get("prompt_id"),
                "prompt_sha256": res.get("prompt_sha256"),
                "reasoning_effort": res.get("reasoning_effort"),
                "timestamp": res["timestamp"],
                "change_level": new["change_level"],
                "confidence": new["confidence"],
                "meaning": new["meaning"],
                "meaning_decisions": new.get("meaning_decisions") or [],
                "footnote_kinds": {n["marker"]: n["reason"] for n in new.get("footnotes") or []},
                "history_weighed": new.get("history_weighed") or "",
            }
            rendered = yaml.safe_dump(rec, allow_unicode=True, sort_keys=False, width=1000)
            tmp = path.with_suffix(".yaml.tmp")
            tmp.write_text(rendered, encoding="utf-8")
            tmp.replace(path)
            changed += 1
    print(f"applied={changed} skipped={skipped} held={held}")
    return 0


# --------------------------------------------------------------------------
# export / import: translate verses Azure refuses with another model
# --------------------------------------------------------------------------

def cmd_export(args: argparse.Namespace) -> int:
    """Write one request bundle per chapter for verses a run lost to the content
    filter (and, with --include-missing, verses still missing)."""
    src_dir = STATE / args.run
    out_dir = STATE / args.out_run / "bundles"
    out_dir.mkdir(parents=True, exist_ok=True)
    (STATE / args.out_run / "system.md").write_text(PROMPT_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    (STATE / args.out_run / "output.schema.json").write_text(json.dumps(OUTPUT_SCHEMA, indent=1))
    n_bundles = n_verses = 0
    for f in sorted(src_dir.rglob("*.json")):
        res = json.loads(f.read_text())
        want = set(res.get("content_filtered") or [])
        if args.include_missing:
            want |= set(res.get("missing") or [])
        if not want:
            continue
        paths = [ROOT / rel for rel in res.get("paths") or []]
        targets = [p for p in paths if load_yaml(p).get("id") in want]
        if not targets:
            continue
        bdir, ch = targets[0].parent.parent, int(targets[0].parent.name)
        files = chapter_files(bdir, ch)
        ctxs = [verse_context(p) for p in targets]
        label = load_yaml(files[0]).get("reference", "").rsplit(" ", 1)[0] or bdir.name
        stem = f"{ch:03d}_{verse_num(targets[0]):03d}-{verse_num(targets[-1]):03d}"
        dest = out_dir / bdir.relative_to(TRANSLATION)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"{stem}.request.md").write_text(build_user_message(label, ch, chapter_text(files), ctxs), encoding="utf-8")
        (dest / f"{stem}.meta.json").write_text(json.dumps({
            "label": label, "chapter": ch, "ids": [c["id"] for c in ctxs],
            "paths": [str(p.relative_to(ROOT)) for p in targets], "from": str(f.relative_to(STATE))}, indent=1))
        n_bundles += 1
        n_verses += len(targets)
    print(f"bundles={n_bundles} verses={n_verses} -> {out_dir}")
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    """Turn <stem>.out.json answers next to each bundle into run results."""
    run_dir = STATE / args.run
    system = PROMPT_PATH.read_text(encoding="utf-8")
    ok = bad = 0
    for meta_path in sorted((run_dir / "bundles").rglob("*.meta.json")):
        meta = json.loads(meta_path.read_text())
        answer = meta_path.with_name(meta_path.name.replace(".meta.json", ".out.json"))
        if not answer.exists():
            print(f"no answer: {answer.relative_to(run_dir)}")
            bad += 1
            continue
        try:
            parsed = json.loads(answer.read_text())
        except json.JSONDecodeError as exc:
            print(f"unparseable: {answer.relative_to(run_dir)}: {exc}")
            bad += 1
            continue
        got, problems = {}, {}
        for v in parsed.get("verses") or []:
            errs = validate_verse(v)
            if v.get("id") in meta["ids"] and not errs:
                got[v["id"]] = v
            elif v.get("id") in meta["ids"]:
                problems[v["id"]] = errs
        missing = [i for i in meta["ids"] if i not in got]
        if problems:
            print(f"invalid in {answer.relative_to(run_dir)}: {problems}")
        rel = meta_path.parent.relative_to(run_dir / "bundles")
        out = run_dir / rel / meta_path.name.replace(".meta.json", ".json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({
            "run": args.run,
            "adjudicator": args.adjudicator,
            "prompt_id": PROMPT_ID,
            "prompt_sha256": sha256(system),
            "deployment": args.deployment,
            "model": args.model,
            "reasoning_effort": None,
            "service_tier": None,
            "timestamp": utc_now(),
            "seconds": None,
            "requests": [],
            "estimated_cost_usd": 0.0,
            "passage_note": parsed.get("passage_note", ""),
            "paths": meta["paths"],
            "verses": [got[i] for i in meta["ids"] if i in got],
            "missing": missing,
            "content_filtered": [],
            "translated_after": meta["from"],
        }, ensure_ascii=False, indent=1))
        ok += 1
        bad += bool(missing)
    print(f"imported={ok} with_problems={bad}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("translate")
    t.add_argument("--run", required=True)
    t.add_argument("--passage", action="append", help="book/chapter[:v1-v2], e.g. nt/john/1:1-18")
    t.add_argument("--book", action="append", help="whole book, e.g. romans or ot/genesis")
    t.add_argument("--deployment", default=DEFAULT_DEPLOYMENT)
    t.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh"])
    t.add_argument("--tier", default="flex", choices=["default", "flex"])
    t.add_argument("--workers", type=int, default=4)
    t.add_argument("--budget", type=float, default=0.0, help="stop starting new requests past this USD estimate")
    t.add_argument("--force", action="store_true")
    t.add_argument("--retry-filtered", action="store_true", help="also redo verses an earlier attempt lost to the content filter")
    t.add_argument("--dry-run", action="store_true")
    t.set_defaults(func=cmd_translate)
    r = sub.add_parser("report")
    r.add_argument("--run", required=True)
    r.set_defaults(func=cmd_report)
    e = sub.add_parser("export", help="write request bundles for verses a run lost to the content filter")
    e.add_argument("--run", required=True)
    e.add_argument("--out-run", required=True)
    e.add_argument("--include-missing", action="store_true")
    e.set_defaults(func=cmd_export)
    i = sub.add_parser("import", help="turn answered bundles into run results")
    i.add_argument("--run", required=True)
    i.add_argument("--model", required=True)
    i.add_argument("--deployment", default="claude-code-subscription")
    i.add_argument("--adjudicator", required=True)
    i.set_defaults(func=cmd_import)
    a = sub.add_parser("apply", help="write a finished run into translation/ YAML (explicit step)")
    a.add_argument("--run", required=True)
    a.add_argument("--hold", help="file of verse paths (translation/...yaml) to leave untouched, one per line")
    a.set_defaults(func=cmd_apply)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
