"""Offline official-chunk token and optional embedding preflight; no DB writes."""
import argparse
import json
from pathlib import Path

from rag.attack_chunks import build
from rag.attack_import import ROOT, parse
from rag.manifest import canonical_hash
from rag.model_lock import load_lock, verify_files, verify_environment, lock_digest


def verified_package():
    snapshot = parse((ROOT / "datasets/attack_official_subset.json").read_bytes())
    pin = parse((ROOT / "datasets/attack_snapshot_manifest.json").read_bytes())
    expected = build(snapshot, pin)
    actual = parse((ROOT / "datasets/attack_official_chunks.json").read_bytes())
    if actual != expected:
        raise ValueError("Chunk package differs from pinned deterministic regeneration")
    return actual


def count_tokens(package, tokenizer, limit):
    if type(limit) is not int or not 1 <= limit <= 8192:
        raise ValueError("Invalid model token limit")
    # Critical: inspect full input, not the silently truncated encoding.
    tokenizer.no_truncation()
    tokenizer.no_padding()
    rows = []
    for chunk in package["chunks"]:
        encoding = tokenizer.encode(chunk["text"], add_special_tokens=True)
        count = len(encoding.ids)
        rows.append({"chunk_id": chunk["chunk_id"], "source_ref": chunk["source_ref"],
                     "content_sha256": chunk["content_sha256"], "tokens_including_special": count,
                     "fits_model_limit": 0 < count <= limit})
    if not rows:
        raise ValueError("Empty chunk package")
    return rows


def check(embed=False):
    package = verified_package()
    lock = load_lock()
    verify_environment(lock)
    path = verify_files(lock)
    # Match FastEmbed's pinned tokenizer setup, then disable its truncation/padding.
    from fastembed.common.preprocessor_utils import load_tokenizer
    tokenizer, _ = load_tokenizer(path)
    config = json.loads((path / "tokenizer_config.json").read_text(encoding="utf-8"))
    limits = [config[key] for key in ("model_max_length", "max_length") if key in config]
    if not limits or any(type(value) is not int for value in limits):
        raise ValueError("Invalid tokenizer context configuration")
    limit = min(limits)
    rows = count_tokens(package, tokenizer, limit)
    fit = all(row["fits_model_limit"] for row in rows)
    embedding = {"performed": False, "vectors": 0, "dimensions": None}
    if embed and fit:
        from rag.pinned_embedding import create_model
        from rag.vector import validate_vector
        model, loaded_lock = create_model()
        if loaded_lock != lock_digest(lock):
            raise ValueError("Loaded embedding lock mismatch")
        vectors = list(model.passage_embed([chunk["text"] for chunk in package["chunks"]]))
        if len(vectors) != len(rows):
            raise ValueError("Embedding count mismatch")
        for vector in vectors:
            validate_vector(vector.tolist())
        embedding = {"performed": True, "vectors": len(vectors), "dimensions": lock.dimensions}
    if lock_digest() != lock_digest(lock) or canonical_hash(verified_package()) != canonical_hash(package):
        raise ValueError("Preflight inputs changed during run")
    return {"report_version": "1.0", "scope": "official_attack_embedding_preflight",
        "chunk_package_sha256": canonical_hash(package), "embedding_lock_sha256": lock_digest(lock),
        "token_limit": limit, "special_tokens_included": True, "truncation_disabled_for_check": True,
        "chunk_count": len(rows), "max_tokens": max(row["tokens_including_special"] for row in rows),
        "all_chunks_fit": fit, "samples": rows, "embedding_check": embedding,
        "approval_granted": False, "active_corpus_changed": False,
        "limitations": ["Checks apply only to the pinned package, tokenizer/runtime and unprefixed passage inputs.",
                        "No query length policy, retrieval quality, graph ingestion or deployment readiness is established.",
                        "No database writes or automatic corpus promotion are performed."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embed", action="store_true", help="Also compute and validate all vectors locally")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = check(args.embed)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    except Exception:
        parser.exit(1, "Embedding preflight failed; verify pinned artifacts/runtime and use an unused output path.\n")
    print(f"Chunks: {report['chunk_count']}; max tokens: {report['max_tokens']}/{report['token_limit']}; all fit: {report['all_chunks_fit']}; vectors checked: {report['embedding_check']['vectors']}")
    if not report["all_chunks_fit"]:
        parser.exit(1, "One or more chunks exceed the model token limit; revise chunking before indexing.\n")


if __name__ == "__main__":
    main()
