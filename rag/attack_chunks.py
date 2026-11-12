"""Lossless deterministic official ATT&CK chunks; no runtime or database changes."""
import argparse
import hashlib
import json
from pathlib import Path
from uuid import uuid5, NAMESPACE_URL

from rag.attack_import import ROOT, load_lock, select, parse
from rag.manifest import canonical_hash

ALGORITHM = "attack-character-windows-v1"
SIZE = 800
OVERLAP = 100


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build(snapshot, pin):
    lock = load_lock()
    if canonical_hash(snapshot) != pin["snapshot_sha256"]:
        raise ValueError("Official snapshot does not match its pinned content")
    if snapshot["source_lock_sha256"] != canonical_hash(lock) or snapshot["source_commit"] != lock["commit"]:
        raise ValueError("Official snapshot source lock mismatch")
    objects = select({"type": "bundle", "objects": snapshot["objects"]}, lock["technique_ids"])
    chunks = []
    for obj in objects:
        reference = next(r for r in obj["external_references"] if r.get("source_name") == "mitre-attack" and r.get("external_id") in lock["technique_ids"])
        full_text = obj["name"] + "\n\n" + obj["description"]
        object_hash = canonical_hash(obj)
        start = 0
        while start < len(full_text):
            end = min(start + SIZE, len(full_text))
            text = full_text[start:end]
            identity = f"{ALGORITHM}:{SIZE}:{OVERLAP}:{snapshot['source_commit']}:{obj['id']}:{object_hash}:{start}:{end}"
            chunks.append({"chunk_id": str(uuid5(NAMESPACE_URL, identity)),
                "source_type": "mitre", "source_ref": reference["external_id"],
                "source_url": reference["url"].rstrip("/") + "/",
                "stix_id": obj["id"], "stix_modified": obj["modified"],
                "source_object_sha256": object_hash, "source_text_sha256": text_hash(full_text),
                "start_character": start, "end_character": end, "text": text,
                "content_sha256": text_hash(text), "content_kind": "official_attack_excerpt"})
            if end == len(full_text):
                break
            start = end - OVERLAP
    return {"chunk_package_version": "1.0", "algorithm": ALGORITHM,
        "chunk_size_characters": SIZE, "overlap_characters": OVERLAP,
        "snapshot_sha256": pin["snapshot_sha256"], "source_commit": snapshot["source_commit"],
        "source_lock_sha256": canonical_hash(lock), "technique_count": len(objects),
        "chunks": chunks, "license": snapshot["license"],
        "review_status": "pending", "approval_granted": False, "active_corpus_changed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        snapshot = parse((ROOT / "datasets/attack_official_subset.json").read_bytes())
        pin = parse((ROOT / "datasets/attack_snapshot_manifest.json").read_bytes())
        package = build(snapshot, pin)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(package, indent=2, ensure_ascii=False) + "\n")
    except Exception:
        parser.exit(1, "Chunk preparation failed: verify pinned inputs and use a new output path.\n")
    print(f"Prepared {len(package['chunks'])} chunks from {package['technique_count']} techniques; active corpus unchanged")


if __name__ == "__main__":
    main()
