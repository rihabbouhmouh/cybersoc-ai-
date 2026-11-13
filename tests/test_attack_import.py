import copy
import json

import pytest
import httpx

from rag import attack_import as importer


def technique(ref="T1110"):
    return {"type": "attack-pattern", "id": "attack-pattern--example", "spec_version": "2.1",
            "name": "Example", "description": "Official test fixture description, not a live source.",
            "modified": "2026-01-01T00:00:00Z", "external_references": [
                {"source_name": "mitre-attack", "external_id": ref,
                 "url": f"https://attack.mitre.org/techniques/{ref}/"}]}


def test_selected_record_preserved_without_rewriting_or_truncating():
    obj = technique()
    obj["description"] = "x" * 4000
    bundle = {"type": "bundle", "objects": [obj]}
    before = copy.deepcopy(bundle)
    assert importer.select(bundle, ["T1110"]) == [obj]
    assert bundle == before


@pytest.mark.parametrize("change", ["revoked", "deprecated", "subtechnique", "url", "spec", "missing"])
def test_unsafe_or_missing_selection_rejected(change):
    obj = technique()
    if change == "revoked": obj["revoked"] = True
    elif change == "deprecated": obj["x_mitre_deprecated"] = True
    elif change == "subtechnique": obj["x_mitre_is_subtechnique"] = True
    elif change == "url": obj["external_references"][0]["url"] = "https://example.com/"
    elif change == "spec": obj["spec_version"] = "2.0"
    else: obj.pop("description")
    with pytest.raises(ValueError):
        importer.select({"type": "bundle", "objects": [obj]}, ["T1110"])


def test_duplicate_stix_ids_rejected():
    with pytest.raises(ValueError):
        importer.select({"type": "bundle", "objects": [technique(), technique()]}, ["T1110"])


def test_duplicate_json_keys_rejected():
    with pytest.raises(ValueError):
        importer.parse('{"objects": [], "objects": []}')


def test_prepare_requires_pinned_bytes_and_preserves_license(tmp_path, monkeypatch):
    raw = json.dumps({"type": "bundle", "objects": [technique()]}).encode()
    license_raw = b"Fixture license notice"
    bundle, license_path, lock_path = [tmp_path / name for name in ("bundle.json", "LICENSE.txt", "lock.json")]
    bundle.write_bytes(raw)
    license_path.write_bytes(license_raw)
    lock_path.write_text("fixture lock")
    lock = {"attack_version": "fixture", "commit": "a" * 40, "technique_ids": ["T1110"],
            "bundle": {"url": "https://example.invalid/fixture", "bytes": len(raw), "sha256": importer.digest(raw)},
            "license": {"url": "https://example.invalid/license", "bytes": len(license_raw), "sha256": importer.digest(license_raw)}}
    monkeypatch.setattr(importer, "load_lock", lambda: lock)
    monkeypatch.setattr(importer, "LOCK_PATH", lock_path)
    result = importer.prepare(bundle, license_path)
    assert result["license"]["text"] == license_raw.decode()
    assert result["approval_granted"] is False and result["active_corpus_changed"] is False
    assert result["review_status"] == "pending"
    bundle.write_bytes(raw.replace(b"Example", b"Changed"))
    with pytest.raises(ValueError):
        importer.prepare(bundle, license_path)


@pytest.mark.parametrize("status,payload", [(302, b"bundle"), (200, b"tamper"), (200, b"bundle-extra")])
def test_fetch_rejects_redirects_tampering_and_oversize(tmp_path, monkeypatch, status, payload):
    entry = {"url": "https://raw.githubusercontent.com/mitre-attack/attack-stix-data/fixture", "bytes": 6,
             "sha256": importer.digest(b"bundle")}
    monkeypatch.setattr(importer, "load_lock", lambda: {"bundle": entry, "license": entry})
    original_client = httpx.Client
    def handler(request):
        assert request.url.host == "raw.githubusercontent.com"
        return httpx.Response(status, content=payload)
    monkeypatch.setattr(importer.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(ValueError):
        importer.fetch(tmp_path)
    assert not (tmp_path / "enterprise-attack.json").exists()


def test_fetch_reuses_only_verified_cached_files_without_network(tmp_path, monkeypatch):
    raw = b"source"
    entry = {"url": "https://example.invalid/", "bytes": len(raw), "sha256": importer.digest(raw)}
    monkeypatch.setattr(importer, "load_lock", lambda: {"bundle": entry, "license": entry})
    for name in ("enterprise-attack.json", "LICENSE.txt"):
        (tmp_path / name).write_bytes(raw)
    original_client = httpx.Client
    def fail(request):
        pytest.fail("Verified cache must not trigger network requests")
    monkeypatch.setattr(importer.httpx, "Client", lambda **kwargs: original_client(
        transport=httpx.MockTransport(fail), **kwargs))
    importer.fetch(tmp_path)


def test_committed_official_subset_matches_pinned_selection_and_license():
    lock = importer.load_lock()
    snapshot = importer.parse((importer.ROOT / "datasets/attack_official_subset.json").read_bytes())
    assert snapshot["source_commit"] == lock["commit"]
    assert snapshot["source_sha256"] == lock["bundle"]["sha256"]
    assert snapshot["source_lock_sha256"] == importer.digest(json.dumps(
        lock, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    assert len(importer.select({"type": "bundle", "objects": snapshot["objects"]}, lock["technique_ids"])) == 9
    assert importer.digest(snapshot["license"]["text"].encode("utf-8")) == lock["license"]["sha256"]
    assert snapshot["approval_granted"] is False and snapshot["active_corpus_changed"] is False
