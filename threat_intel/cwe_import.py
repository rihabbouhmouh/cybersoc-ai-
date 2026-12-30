"""Pinned operator-only CWE subset import; no live agent enrichment or promotion."""
import argparse
import json
import re
import ssl
from pathlib import Path

import httpx

from rag.attack_import import ROOT, parse, verified_bytes, digest
from rag.manifest import canonical_hash

IDS = ("20", "74", "78", "79", "89", "502")
LOCK_PATH = ROOT / "datasets/cwe_source_lock.json"


def load_lock():
    lock = parse(LOCK_PATH.read_bytes())
    expected = {"version.json": "https://cwe-api.mitre.org/api/v1/cwe/version",
                "terms.html": "https://cwe.mitre.org/about/termsofuse.html",
                **{f"weakness-{ref}.json": f"https://cwe-api.mitre.org/api/v1/cwe/weakness/{ref}" for ref in IDS}}
    if lock["lock_version"] != "1.0" or not re.fullmatch(r"[0-9]+\.[0-9]+", lock["content_version"]) or lock["weakness_ids"] != list(IDS) or set(lock["files"]) != set(expected):
        raise ValueError("Invalid CWE source selection")
    for name, url in expected.items():
        entry = lock["files"][name]
        if entry["url"] != url or type(entry["bytes"]) is not int or not 1 <= entry["bytes"] <= 2_000_000 or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]):
            raise ValueError("Invalid CWE source pin")
    return lock


def select_record(data, ref):
    rows = data.get("Weaknesses")
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("Expected one CWE weakness")
    record = rows[0]
    if record.get("ID") != ref or not record.get("Name") or not record.get("Description") or record.get("Status") not in ("Stable", "Draft", "Incomplete"):
        raise ValueError("Invalid CWE weakness identity or status")
    return record


def prepare(directory):
    lock = load_lock()
    directory = Path(directory)
    source = {name: verified_bytes(directory / name, entry) for name, entry in lock["files"].items()}
    version = parse(source["version.json"])
    if version["ContentVersion"] != lock["content_version"]:
        raise ValueError("CWE version mismatch")
    records = [{"source_ref": f"CWE-{ref}", "source_url": lock["files"][f"weakness-{ref}.json"]["url"],
                "raw_sha256": lock["files"][f"weakness-{ref}.json"]["sha256"],
                "record": select_record(parse(source[f"weakness-{ref}.json"]), ref)} for ref in IDS]
    return {"snapshot_version": "1.0", "content_kind": "official_cwe_subset", "version": version,
            "source_lock_sha256": canonical_hash(lock), "records": records,
            "terms_of_use": {"url": lock["files"]["terms.html"]["url"],
                "raw_sha256": digest(source["terms.html"]), "html": source["terms.html"].decode("utf-8")},
            "review_status": "pending", "approval_granted": False, "active_corpus_changed": False}


def load_snapshot():
    snapshot = parse((ROOT / "datasets/cwe_official_subset.json").read_bytes())
    pin = parse((ROOT / "datasets/cwe_snapshot_manifest.json").read_bytes())
    if canonical_hash(snapshot) != pin["snapshot_sha256"] or snapshot["source_lock_sha256"] != canonical_hash(load_lock()):
        raise ValueError("CWE snapshot pin mismatch")
    return snapshot


def fetch_files(directory, files):
    """Internal helper: callers must validate filenames/URLs using their source lock."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(verify=ssl.create_default_context(), trust_env=False, follow_redirects=False, timeout=30) as client:
        for name, entry in files.items():
            destination = directory / name
            if destination.exists():
                verified_bytes(destination, entry)
                continue
            body = bytearray()
            with client.stream("GET", entry["url"], headers={"Accept-Encoding": "identity"}) as response:
                if response.status_code != 200 or response.headers.get("Content-Encoding", "identity").lower() not in ("identity", ""):
                    raise ValueError("Unexpected CWE source response")
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > entry["bytes"]:
                        raise ValueError("CWE source size exceeded")
                    body.extend(chunk)
            if len(body) != entry["bytes"] or digest(body) != entry["sha256"]:
                raise ValueError("CWE source changed; review a new lock instead of silently updating")
            with destination.open("xb") as stream:
                stream.write(body)


def fetch(directory):
    fetch_files(directory, load_lock()["files"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "prepare", "lookup"])
    parser.add_argument("--directory", type=Path, default=ROOT / ".cache/cwe_source")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--source-ref", choices=[f"CWE-{ref}" for ref in IDS])
    args = parser.parse_args()
    try:
        if args.command == "fetch":
            fetch(args.directory)
            print("Pinned CWE source files verified")
        elif args.command == "prepare":
            if args.output is None:
                raise ValueError("Output required")
            snapshot = prepare(args.directory)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
            print("Prepared six official CWE records; review pending; runtime unchanged")
        else:
            snapshot = load_snapshot()
            entry = next(row for row in snapshot["records"] if row["source_ref"] == args.source_ref)
            print(json.dumps({"source_ref": entry["source_ref"], "name": entry["record"]["Name"],
                "description": entry["record"]["Description"], "source_url": entry["source_url"],
                "record_sha256": canonical_hash(entry["record"]), "content_version": snapshot["version"]["ContentVersion"],
                "review_status": "pending", "warning": "Weakness knowledge, not a CVE finding or proof that a host is vulnerable."}, indent=2))
    except Exception:
        parser.exit(1, "CWE operation failed; verify pinned inputs, source availability and unused output path.\n")


if __name__ == "__main__":
    main()
