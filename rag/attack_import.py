"""Pinned official ATT&CK snapshot preparation, separate from the active corpus."""
import argparse
import hashlib
import json
import re
import ssl
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "datasets/attack_source_lock.json"
MAX_BYTES = 128 * 1024 * 1024


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def parse(raw):
    def unique_keys(pairs):
        data = {}
        for key, value in pairs:
            if key in data:
                raise ValueError("Duplicate JSON key")
            data[key] = value
        return data
    return json.loads(raw, object_pairs_hook=unique_keys)


def load_lock():
    lock = parse(LOCK_PATH.read_bytes())
    if lock["lock_version"] != "1.0" or not re.fullmatch(r"[a-f0-9]{40}", lock["commit"]) or not re.fullmatch(r"[0-9]+\.[0-9]+", lock["attack_version"]):
        raise ValueError("Invalid source lock")
    base = f"https://raw.githubusercontent.com/mitre-attack/attack-stix-data/{lock['commit']}/"
    for key, suffix in (("bundle", f"enterprise-attack/enterprise-attack-{lock['attack_version']}.json"), ("license", "LICENSE.txt")):
        item = lock[key]
        if item["url"] != base + suffix or not re.fullmatch(r"[a-f0-9]{64}", item["sha256"]):
            raise ValueError("Invalid source identity")
        if type(item["bytes"]) is not int or not 1 <= item["bytes"] <= MAX_BYTES:
            raise ValueError("Invalid source size")
    refs = lock["technique_ids"]
    if not refs or len(refs) > 100 or len(set(refs)) != len(refs) or any(not re.fullmatch(r"T[0-9]{4}", ref) for ref in refs):
        raise ValueError("Invalid selection")
    return lock


def verified_bytes(path, entry):
    with Path(path).open("rb") as stream:
        raw = stream.read(entry["bytes"] + 1)
    if len(raw) != entry["bytes"] or digest(raw) != entry["sha256"]:
        raise ValueError("Source hash or size mismatch")
    return raw


def select(bundle, refs):
    if bundle.get("type") != "bundle" or not isinstance(bundle.get("objects"), list):
        raise ValueError("Expected STIX bundle")
    selected, stix_ids = {}, set()
    for obj in bundle["objects"]:
        if not isinstance(obj, dict) or not isinstance(obj.get("id"), str) or obj["id"] in stix_ids:
            raise ValueError("Invalid or duplicate STIX object identity")
        stix_ids.add(obj["id"])
        if obj.get("type") != "attack-pattern" or obj.get("revoked", False) or obj.get("x_mitre_deprecated", False):
            continue
        mitre_refs = [r for r in obj.get("external_references", []) if r.get("source_name") == "mitre-attack" and r.get("external_id") in refs]
        if not mitre_refs:
            continue
        if len(mitre_refs) != 1:
            raise ValueError("Ambiguous MITRE identity")
        ref = mitre_refs[0]["external_id"]
        if mitre_refs[0].get("url", "").rstrip("/") != f"https://attack.mitre.org/techniques/{ref}":
            raise ValueError("Technique reference URL mismatch")
        if ref in selected or obj.get("spec_version") != "2.1" or not obj.get("name") or not obj.get("description") or not obj.get("modified"):
            raise ValueError("Invalid selected technique")
        if obj.get("x_mitre_is_subtechnique", False):
            raise ValueError("Parent technique selection required")
        selected[ref] = obj
    if set(selected) != set(refs):
        raise ValueError("Selected technique missing, revoked or deprecated")
    return [selected[ref] for ref in sorted(refs)]


def prepare(bundle_path, license_path):
    lock = load_lock()
    raw = verified_bytes(bundle_path, lock["bundle"])
    license_raw = verified_bytes(license_path, lock["license"])
    objects = select(parse(raw), lock["technique_ids"])
    return {"snapshot_version": "1.0", "content_kind": "official_attack_stix_subset",
            "attack_version": lock["attack_version"], "source_commit": lock["commit"],
            "source_url": lock["bundle"]["url"], "source_sha256": digest(raw),
            "source_lock_sha256": digest(json.dumps(lock, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")),
            "selection": {"parent_technique_ids": sorted(lock["technique_ids"]),
                          "other_stix_object_types_imported": False},
            "objects": objects, "license": {"url": lock["license"]["url"],
                "sha256": digest(license_raw), "text": license_raw.decode("utf-8", errors="strict")},
            "review_status": "pending", "approval_granted": False,
            "active_corpus_changed": False}


def fetch(directory):
    lock = load_lock()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(verify=ssl.create_default_context(), trust_env=False, follow_redirects=False, timeout=60) as client:
        for key, filename in (("bundle", "enterprise-attack.json"), ("license", "LICENSE.txt")):
            entry, destination = lock[key], directory / filename
            if destination.exists():
                verified_bytes(destination, entry)
                continue
            body = bytearray()
            with client.stream("GET", entry["url"], headers={"Accept-Encoding": "identity"}) as response:
                if response.status_code != 200 or response.headers.get("Content-Encoding", "identity").lower() not in ("identity", ""):
                    raise ValueError("Unexpected source response")
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > entry["bytes"]:
                        raise ValueError("Source exceeds pinned size")
                    body.extend(chunk)
            if len(body) != entry["bytes"] or digest(body) != entry["sha256"]:
                raise ValueError("Downloaded source does not match lock")
            with destination.open("xb") as stream:
                stream.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    download = sub.add_parser("fetch", help="Explicit fixed-source download; never called by runtime tools")
    download.add_argument("--directory", type=Path, default=ROOT / ".cache/attack_source")
    stage = sub.add_parser("prepare", help="Offline verified extraction; no database writes")
    stage.add_argument("--bundle", type=Path, required=True)
    stage.add_argument("--license", type=Path, required=True)
    stage.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "fetch":
            fetch(args.directory)
            print("Pinned ATT&CK bundle and license verified locally")
        else:
            snapshot = prepare(args.bundle, args.license)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
            print(f"Prepared {len(snapshot['objects'])} official technique records; review pending; active corpus unchanged")
    except Exception:
        parser.exit(1, "ATT&CK import failed: check pinned inputs, connectivity and unused output paths.\n")


if __name__ == "__main__":
    main()
