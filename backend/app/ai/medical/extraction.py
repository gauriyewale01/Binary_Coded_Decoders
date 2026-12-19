"""Rule-based extraction of medical-relevant signals from victim-reported text.

This is NOT clinical triage. It matches words from an approved lexicon (en/hi/mr) and
reports which rule matched and why, so a human officer can review the case.
"""
import json
import re
import unicodedata
from functools import lru_cache

LEVEL_ORDER = {"routine": 1, "priority": 2, "urgent": 3}
_LANGS = ("en", "hi", "mr")
_CLAUSE_SPLIT = re.compile(r"[.,;!?\n।|]+|\s(?:but|however|और लेकिन|लेकिन|पण|परंतु)\s", re.I)
_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_PEOPLE = re.compile(
    r"(\d{1,4})\s*(?:\+\s*)?(?:people|persons|person|victims|injured|patients|members|"
    r"adults|children|kids|लोग|व्यक्ती|जण|मरीज|घायल|जखमी)", re.I)
_FAMILY_OF = re.compile(r"(?:family|group) of (\d{1,4})", re.I)


@lru_cache(maxsize=4)
def load_rules(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    for key in ("version", "approval_status", "rules", "context", "negation"):
        if key not in data:
            raise ValueError(f"Rules file {path} is missing '{key}'.")
    for rule in data["rules"]:
        if rule.get("level") not in LEVEL_ORDER:
            raise ValueError(f"Rule {rule.get('id')} has an invalid level.")
    data["_compiled"] = {r["id"]: _compile(r) for r in data["rules"] + data["context"]}
    neg_latin = [w.lower() for w in data["negation"].get("en", [])]
    neg_dev = [w for l in ("hi", "mr") for w in data["negation"].get(l, [])]
    data["_neg_latin"], data["_neg_dev"] = neg_latin, neg_dev
    return data


def _compile(rule):
    out = []
    for lang in _LANGS:
        for term in rule.get(lang, []):
            t = unicodedata.normalize("NFC", term).strip().lower()
            if not t:
                continue
            if _DEVANAGARI.search(t):
                out.append(re.compile(re.escape(t)))
            else:
                prefix = t.endswith("*")
                body = re.escape(t.rstrip("*"))
                out.append(re.compile(r"(?<!\w)" + body + (r"\w*" if prefix else r"(?!\w)"), re.I))
    return out


def _normalize(text):
    return unicodedata.normalize("NFC", text or "").lower()


def _negated(clause, start, end, rules):
    before = clause[:start].split()[-3:]
    after = clause[end:].split()[:3]
    for tok in before:
        tok = tok.strip("\"'()[]")
        if tok in rules["_neg_latin"] or tok.endswith("n't") or tok in rules["_neg_dev"]:
            return True
    for tok in after:
        if tok.strip("\"'()[]") in rules["_neg_dev"]:
            return True
    return False


def _snippet(clause, start, end):
    s, e = max(0, start - 25), min(len(clause), end + 25)
    return clause[s:e].strip()


def extract(text, rules):
    """Return dict(active, negated, context, people_count, word_count)."""
    norm = _normalize(text)
    clauses = [c for c in _CLAUSE_SPLIT.split(norm) if c and c.strip()]
    found, negated, context = {}, {}, {}
    for clause in clauses:
        for rule in rules["rules"]:
            for rx in rules["_compiled"][rule["id"]]:
                m = rx.search(clause)
                if not m:
                    continue
                entry = {"rule_id": rule["id"], "category": rule["category"], "label": rule["label"],
                         "level": rule["level"], "rationale": rule["rationale"],
                         "matched_text": _snippet(clause, m.start(), m.end())}
                if rule.get("negatable", True) and _negated(clause, m.start(), m.end(), rules):
                    negated.setdefault(rule["id"], entry)
                else:
                    found.setdefault(rule["id"], entry)
                break
        for rule in rules["context"]:
            for rx in rules["_compiled"][rule["id"]]:
                m = rx.search(clause)
                if m and not _negated(clause, m.start(), m.end(), rules):
                    context.setdefault(rule["id"], {
                        "rule_id": rule["id"], "category": rule["category"], "label": rule["label"],
                        "rationale": rule["rationale"], "matched_text": _snippet(clause, m.start(), m.end())})
                    break
    # a more severe rule in the same category supersedes a milder one
    by_cat = {}
    for e in found.values():
        by_cat.setdefault(e["category"], []).append(e)
    active = []
    for items in by_cat.values():
        top = max(LEVEL_ORDER[i["level"]] for i in items)
        active.extend(i for i in items if LEVEL_ORDER[i["level"]] == top)
    active.sort(key=lambda e: (-LEVEL_ORDER[e["level"]], e["rule_id"]))
    active_ids = {e["rule_id"] for e in active}
    neg = [e for k, e in negated.items() if k not in found and e["category"] not in {a["category"] for a in active}]
    counts = [int(n) for n in _PEOPLE.findall(norm)] + [int(n) for n in _FAMILY_OF.findall(norm)]
    counts = [c for c in counts if 0 < c <= 1000]
    return {
        "active": active,
        "negated": neg,
        "context": sorted(context.values(), key=lambda e: e["rule_id"]),
        "people_count": max(counts) if counts else None,
        "word_count": len(norm.split()),
    }
