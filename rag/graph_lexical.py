"""Corpus-only BM25 anchors; no labels, query logs or model-generated Cypher."""
import math
import re
import unicodedata
from collections import Counter

VERSION = "official-graph-bm25-v1"
STOPWORDS = frozenset("a an and are as at be been by can could did do does for from had has have how i if in into is it its may of on or our should that the their these they this those to was we were what when where which who will with would you your".split())


def tokens(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"\(citation:[^)]*\)", " ", text)
    text = re.sub(r"https?://[^\s)]+", " ", text)
    return [word for word in re.findall(r"[a-z0-9]+", text) if word not in STOPWORDS and len(word) > 1]


def scores(query, documents):
    """Generic BM25 k1=1.2/b=.75 with deterministic zero-overlap behavior."""
    query_tokens = set(tokens(query))
    counts = {key: Counter(tokens(text)) for key, text in documents.items()}
    lengths = {key: sum(count.values()) for key, count in counts.items()}
    total = len(counts)
    average = sum(lengths.values()) / total if total else 0
    result = dict.fromkeys(documents, 0.)
    if not query_tokens or not average:
        return result
    for term in sorted(query_tokens):
        frequency = sum(term in count for count in counts.values())
        inverse = math.log(1 + (total - frequency + .5) / (frequency + .5))
        for key, count in counts.items():
            occurrence = count[term]
            if occurrence:
                result[key] += inverse * occurrence * 2.2 / (occurrence + 1.2 * (.25 + .75 * lengths[key] / average))
    return result


def anchors(query, objects, allowed_refs=None):
    documents, names = {}, {}
    for obj in objects:
        reference = next(row["external_id"] for row in obj["external_references"] if row.get("source_name") == "mitre-attack")
        if allowed_refs is not None and reference not in allowed_refs:
            continue
        documents[reference] = obj["name"] + "\n\n" + obj["description"]
        names[reference] = obj["name"]
    lexical = scores(query, documents)
    explicit = set(re.findall(r"\bT[0-9]{4}\b", query.upper()))
    ranked = []
    for ref in documents:
        named = bool(re.search(r"(?<!\w)" + re.escape(names[ref]) + r"(?!\w)", query, re.IGNORECASE))
        priority = 2 if ref in explicit else 1 if named else 0
        if priority or lexical[ref] > 0:
            ranked.append({"source_ref": ref, "priority": priority, "lexical_score": lexical[ref],
                           "score": 1. if priority == 2 else .8 if priority == 1 else .75 * lexical[ref] / (1 + lexical[ref])})
    return sorted(ranked, key=lambda row: (-row["priority"], -row["lexical_score"], row["source_ref"]))


def select_chunks(query, ranked, chunks, top_k):
    """Rank excerpts within each technique, then round-robin for source coverage."""
    lexical = scores(query, {chunk["chunk_id"]: chunk["text"] for chunk in chunks})
    groups = {row["source_ref"]: sorted(
        [chunk for chunk in chunks if chunk["source_ref"] == row["source_ref"]],
        key=lambda chunk: (-lexical[chunk["chunk_id"]], chunk["start_character"], chunk["chunk_id"])) for row in ranked}
    selected = []
    for number in range(max((len(group) for group in groups.values()), default=0)):
        for row in ranked:
            group = groups[row["source_ref"]]
            if number < len(group):
                selected.append((group[number], row["score"]))
                if len(selected) == top_k:
                    return selected
    return selected
