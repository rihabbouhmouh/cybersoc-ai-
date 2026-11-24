"""Official commit-pinned CVE records and explicit provider-attributed CWE claims."""
import argparse
import json
import re
from pathlib import Path

from rag.attack_import import ROOT, parse, verified_bytes
from rag.manifest import canonical_hash
from threat_intel.cwe_import import load_snapshot as load_cwe, fetch_files

IDS = ("CVE-2021-44228", "CVE-2023-34362")


def load_lock():
    lock = parse((ROOT / "datasets/cve_source_lock.json").read_bytes())
    if lock["lock_version"] != "1.0" or not re.fullmatch(r"[a-f0-9]{40}", lock["commit"]) or lock["cve_ids"] != list(IDS):
        raise ValueError("Invalid CVE source lock")
    base = f"https://raw.githubusercontent.com/CVEProject/cvelistV5/{lock['commit']}/"
    urls = {"CVE-2021-44228.json": base + "cves/2021/44xxx/CVE-2021-44228.json",
            "CVE-2023-34362.json": base + "cves/2023/34xxx/CVE-2023-34362.json",
            "README.md": base + "README.md", "terms.html": "https://cveproject.github.io/docs/terms.html"}
    if set(lock["files"]) != set(urls):
        raise ValueError("Invalid CVE file selection")
    for name, url in urls.items():
        entry = lock["files"][name]
        if entry["url"] != url or type(entry["bytes"]) is not int or not 1 <= entry["bytes"] <= 2_000_000 or not re.fullmatch(r"[a-f0-9]{64}", entry["sha256"]):
            raise ValueError("Invalid CVE source identity")
    return lock


def assertions(record, cve_id, known_cwes):
    metadata = record["cveMetadata"]
    if record.get("dataType") != "CVE_RECORD" or record.get("dataVersion") not in ("5.0", "5.1", "5.1.1") or metadata["cveId"] != cve_id:
        raise ValueError("Invalid CVE identity/format")
    if metadata["state"] == "REJECTED":
        return []
    if metadata["state"] != "PUBLISHED":
        raise ValueError("Nonpublic CVE state")
    containers = record["containers"]
    entries = [("/containers/cna", containers["cna"])] + [
        (f"/containers/adp/{index}", value) for index, value in enumerate(containers.get("adp", []))]
    rows = []
    for path, container in entries:
        for index, problem in enumerate(container.get("problemTypes", [])):
            for number, description in enumerate(problem["descriptions"]):
                cwe = description.get("cweId")
                if cwe is None:  # Never infer a mapping from prose, CVSS or product names.
                    continue
                if not isinstance(cwe, str) or not re.fullmatch(r"CWE-[1-9][0-9]*", cwe):
                    raise ValueError("Invalid structured weakness ID")
                provider = container["providerMetadata"]
                if not provider.get("orgId"):
                    raise ValueError("Mapping provider identity missing")
                rows.append({"cve_id": cve_id, "cwe_id": cwe, "container_path": path,
                    "assertion_path": f"{path}/problemTypes/{index}/descriptions/{number}",
                    "provider": provider, "assertion": description,
                    "assertion_sha256": canonical_hash(description),
                    "source_record_sha256": canonical_hash(record), "weakness_in_subset": cwe in known_cwes})
    return rows


def prepare(directory):
    lock, cwe = load_lock(), load_cwe()
    source = {name: verified_bytes(Path(directory) / name, entry) for name, entry in lock["files"].items()}
    records, links = [], []
    known = {row["source_ref"] for row in cwe["records"]}
    for cve_id in IDS:
        record = parse(source[cve_id + ".json"])
        links.extend(assertions(record, cve_id, known))
        records.append({"source_ref": cve_id, "source_url": lock["files"][cve_id + ".json"]["url"],
                        "raw_sha256": lock["files"][cve_id + ".json"]["sha256"], "record": record})
    return {"snapshot_version": "1.0", "source_commit": lock["commit"], "source_lock_sha256": canonical_hash(lock),
        "cwe_snapshot_sha256": canonical_hash(cwe), "records": records, "weakness_assertions": links,
        "terms_of_use": {"url": lock["files"]["terms.html"]["url"],
            "raw_sha256": lock["files"]["terms.html"]["sha256"], "html": source["terms.html"].decode("utf-8")},
        "repository_readme": source["README.md"].decode("utf-8"),
        "review_status": "pending", "approval_granted": False, "active_corpus_changed": False}


def load_snapshot():
    snapshot = parse((ROOT / "datasets/cve_official_subset.json").read_bytes())
    pin = parse((ROOT / "datasets/cve_snapshot_manifest.json").read_bytes())
    if canonical_hash(snapshot) != pin["snapshot_sha256"] or snapshot["source_lock_sha256"] != canonical_hash(load_lock()) or snapshot["cwe_snapshot_sha256"] != canonical_hash(load_cwe()):
        raise ValueError("CVE/CWE snapshot pins differ")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fetch", "prepare"], nargs="?", default="prepare")
    parser.add_argument("--directory", type=Path, default=ROOT / ".cache/cve_source")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "fetch":
            fetch_files(args.directory, load_lock()["files"])
            print("Pinned CVE files verified")
            return
        if args.output is None:
            raise ValueError("Output path required")
        snapshot = prepare(args.directory)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n")
    except Exception:
        parser.exit(1, "CVE import failed; verify pinned local files and use an unused output path.\n")
    print(f"Prepared two official CVEs and {len(snapshot['weakness_assertions'])} structured CWE assertions; review pending")


if __name__ == "__main__":
    main()
