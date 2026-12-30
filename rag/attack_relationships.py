"""Bounded official malware/USES extraction from the pinned source bundle."""
import argparse
import json
import re
from pathlib import Path

from rag.attack_import import ROOT, load_lock, verified_bytes, parse, select
from rag.manifest import canonical_hash

LIMIT = 20


def active(obj):
    return not obj.get("revoked", False) and not obj.get("x_mitre_deprecated", False)


def software_ref(obj):
    references = [row for row in obj.get("external_references", []) if row.get("source_name") == "mitre-attack"]
    if len(references) != 1:
        raise ValueError("Ambiguous malware source identity")
    row = references[0]
    ref = row.get("external_id", "")
    if not re.fullmatch(r"S[0-9]{4}", ref) or row.get("url", "").rstrip("/") != f"https://attack.mitre.org/software/{ref}":
        raise ValueError("Invalid malware source reference")
    return ref


def extract(bundle, refs):
    techniques = select(bundle, refs)  # Also rejects duplicate identities anywhere in the bundle.
    targets = {row["id"] for row in techniques}
    objects = {obj["id"]: obj for obj in bundle["objects"]}
    eligible = []
    for obj in bundle["objects"]:
        if obj.get("type") != "relationship" or obj.get("relationship_type") != "uses" or not active(obj) or obj.get("target_ref") not in targets:
            continue
        source = objects.get(obj.get("source_ref"))
        if source is None:
            raise ValueError("Dangling relationship source")
        if source.get("type") != "malware" or not active(source):
            continue
        if obj.get("spec_version") != "2.1" or not obj.get("modified"):
            raise ValueError("Invalid relationship metadata")
        if source.get("spec_version") != "2.1" or not source.get("name") or not source.get("modified"):
            raise ValueError("Invalid malware metadata")
        software_ref(source)
        eligible.append(obj)
    candidates = {obj["source_ref"] for obj in eligible}
    ordered = sorted(candidates, key=lambda key: (software_ref(objects[key]), key))
    identities = [software_ref(objects[key]) for key in ordered]
    if len(identities) != len(set(identities)):
        raise ValueError("Duplicate malware external identity")
    chosen = ordered[:LIMIT]
    selected_relationships = sorted([obj for obj in eligible if obj["source_ref"] in chosen], key=lambda obj: obj["id"])
    if not chosen:
        raise ValueError("No active malware relationships selected")
    return {"techniques": techniques, "malware": [objects[key] for key in chosen],
            "relationships": selected_relationships,
            "eligible_malware_count": len(candidates), "eligible_relationship_count": len(eligible)}


def prepare(bundle_path, license_path):
    lock = load_lock()
    raw = verified_bytes(bundle_path, lock["bundle"])
    license_raw = verified_bytes(license_path, lock["license"])
    selected = extract(parse(raw), lock["technique_ids"])
    return {"snapshot_version": "1.0", "content_kind": "official_attack_malware_relationship_subset",
        "source_commit": lock["commit"], "source_url": lock["bundle"]["url"],
        "source_sha256": lock["bundle"]["sha256"], "source_lock_sha256": canonical_hash(lock),
        "selection": {"malware_limit": LIMIT, "order": "ascending_mitre_software_id",
                      "parent_technique_ids": sorted(lock["technique_ids"])}, **selected,
        "license": {"url": lock["license"]["url"], "sha256": lock["license"]["sha256"],
                    "text": license_raw.decode("utf-8")},
        "review_status": "pending", "approval_granted": False, "active_corpus_changed": False}


def load_snapshot():
    snapshot = parse((ROOT / "datasets/attack_malware_subset.json").read_bytes())
    pin = parse((ROOT / "datasets/attack_malware_manifest.json").read_bytes())
    lock = load_lock()
    if canonical_hash(snapshot) != pin["snapshot_sha256"] or snapshot["source_lock_sha256"] != canonical_hash(lock):
        raise ValueError("Malware snapshot pin mismatch")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--license", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        snapshot = prepare(args.bundle, args.license)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
    except Exception:
        parser.exit(1, "Official relationship extraction failed; verify pinned inputs and unused output path.\n")
    print(f"Prepared {len(snapshot['malware'])} malware records and {len(snapshot['relationships'])} USES relationships; review pending")


if __name__ == "__main__":
    main()
