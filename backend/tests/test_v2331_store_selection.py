"""V2.3.3.1 Phase C - explicit prediction-store selection (owner prompt section 8; owner tests E, F, G, H, I, J).

Synthetic stores are written to tmp_path with the V2.3.3 CaptureStore (the approved store-2 is never opened for
writing). Hand-built chains are used only where the CaptureStore itself would refuse the defect (duplicates).
"""

import copy
import hashlib
import inspect
import json
import os
from datetime import date
from pathlib import Path

import pytest

from v233_fixtures import CREATED_AT, EXTRACT_READ_AT, IMPORTED, daily_league, schedule_row, tipoff_payload, \
    yahoo_membership

from app.learning import artifacts as art
from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import snapshots as snap
from app.learning import store_selection as sel

STORE2_SHA = "b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b"
REPO = Path(__file__).resolve().parents[2]


def _artifact(name, version, extra=0):
    return art.build_artifact(name=name, version=version, training_cutoff="2026-12-22",
        training_sample={"rows": 10 + extra}, features=["fp"], parameters={"k": extra},
        validation_metrics={}, created_at="2026-12-28T00:00:00+00:00")


def _identity(record):
    record["prediction_id"] = cap.prediction_identity(record)
    record["idempotency_key"] = cap.idempotency_key(record)
    return record


def _shadow(record, model, artifact_version):
    out = copy.deepcopy(record)
    out.update({"model_id": model, "role": cap.CHALLENGER_ROLE, "model_version": f"v232-model-{model}",
        "model_artifact_version": artifact_version, "classification": cap.SHADOW_PREDICTION})
    return _identity(out)


def build(tmp_path, *, shadow=True, games=1):
    """A synthetic store (A genuine + B shadow) with its artifacts and a registry entry; returns (root, registry)."""
    extract = daily_league(date(2026, 11, 20), 38)
    data = ds.build_dataset(extract)
    adoc, bdoc = _artifact("A", "waiver-season-blend-phase8"), _artifact("B", "v232-B-W8", 1)
    root = tmp_path / "root"
    (root / "artifacts").mkdir(parents=True)
    names = {"A": art.write_artifact(root / "artifacts", adoc).name, "B": art.write_artifact(root / "artifacts",
        bdoc).name}
    versions = {"A": f"{adoc['version']}@sha256:{adoc['sha256'][:16]}",
        "B": f"{bdoc['version']}@sha256:{bdoc['sha256'][:16]}"}
    schedule = [schedule_row(900 + i, date(2026, 12, 28), *(("T1", "T2"), ("T3", "T4"))[i], tipoff_payload())
        for i in range(games)]
    records = cap.capture_predictions(data, schedule, created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",), membership=yahoo_membership(extract), global_sources={"league_settings": IMPORTED},
        artifact_versions=versions)
    if shadow:
        records += [_shadow(r, "B", versions["B"]) for r in records]
    path = root / "store" / "pregame.jsonl"
    cap.CaptureStore(path).append_many(records)
    entry = sel.ApprovedStore(store_id="synthetic-store", relative_path="store/pregame.jsonl",
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), count=len(records),
        head_last_sha256=json.loads(path.with_name("pregame.jsonl.head.json").read_text())["last_sha256"],
        schema_version=cap.SCHEMA_VERSION, artifacts_dir="artifacts", artifacts=names,
        evidence_label=sel.SYNTHETIC_TEST, approved=True, note="synthetic test store")
    return root, {entry.store_id: entry}, records


def _select(root, registry, store_id="synthetic-store", path="store/pregame.jsonl"):
    return sel.select_store(store_id, root / path, root=root, registry=registry)


def _write_chain(path, records):
    """Hand-built valid chain (bypasses CaptureStore's own duplicate refusal) for selection-level duplicate tests."""
    previous, lines = snap.GENESIS, []
    for i, record in enumerate(records, start=1):
        row = {**record, "sequence": i, "prev_record_sha256": previous}
        previous = hashlib.sha256(snap._canonical(row)).hexdigest()
        lines.append(json.dumps({"record": row, "sha256": previous}, sort_keys=True, separators=(",", ":")) + "\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines))
    path.with_name(path.name + ".head.json").write_text(json.dumps({"schema_version": cap.SCHEMA_VERSION,
        "count": len(records), "last_sha256": previous}) + "\n")
    return previous


def _reregister(registry, path, **over):
    entry = registry["synthetic-store"]
    fields = {**entry.__dict__, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "head_last_sha256": json.loads(path.with_name(path.name + ".head.json").read_text())["last_sha256"], **over}
    return {entry.store_id: sel.ApprovedStore(**fields)}


# ---------------------------------------------------------------- E. immutable store preservation

def test_e_selection_reads_without_modifying_the_store(tmp_path):
    root, registry, records = build(tmp_path)
    path = root / "store" / "pregame.jsonl"
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in path.parent.iterdir()}
    chosen = _select(root, registry)
    after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in path.parent.iterdir()}
    assert before == after          # no rewrite, no lock file, no new file
    assert len(chosen.records) == len(records)
    assert chosen.provenance["sha256"] == registry["synthetic-store"].sha256


def test_e_registry_pins_store2_and_keeps_store1_preserved_but_not_approved():
    store2 = sel.REGISTRY["v233-pregame-store-2"]
    assert store2.approved and store2.sha256 == STORE2_SHA and store2.count == 1795
    assert store2.evidence_label == sel.GENUINE_PREGAME
    assert store2.relative_path == "qa-work/v233-learning-from-mistakes/runs/pregame-store-2/pregame.jsonl"
    store1 = sel.REGISTRY["v233-pregame-store-1"]
    assert store1.approved is False and "preserved" in store1.note.lower()
    with pytest.raises(sel.StoreSelectionError, match="not approved"):
        sel.select_store("v233-pregame-store-1", REPO / store1.relative_path, root=REPO)


def test_e_real_store2_is_selected_when_present():
    path = REPO / sel.REGISTRY["v233-pregame-store-2"].relative_path
    if not path.exists():
        pytest.skip("store-2 is not mounted in this test environment (verified by the offline run instead)")
    chosen = sel.select_store("v233-pregame-store-2", path, root=REPO)
    assert chosen.provenance["count"] == 1795 and chosen.provenance["sha256"] == STORE2_SHA


# ---------------------------------------------------------------- F. explicit store selection

@pytest.mark.parametrize("store_id", [None, "", "latest", "newest"])
def test_f_store_id_must_be_explicit_and_registered(tmp_path, store_id):
    root, registry, _ = build(tmp_path)
    with pytest.raises(sel.StoreSelectionError):
        _select(root, registry, store_id=store_id)


def test_f_path_must_be_the_registered_file_not_a_directory_or_symlink(tmp_path):
    root, registry, _ = build(tmp_path)
    with pytest.raises(sel.StoreSelectionError, match="registered"):
        _select(root, registry, path="store")                          # directory: no scanning
    other = root / "elsewhere" / "pregame.jsonl"
    other.parent.mkdir()
    other.write_bytes((root / "store" / "pregame.jsonl").read_bytes())
    with pytest.raises(sel.StoreSelectionError, match="registered"):
        _select(root, registry, path="elsewhere/pregame.jsonl")        # identical bytes, other path
    real = root / "store" / "pregame.jsonl"
    moved = root / "store" / "real.jsonl"
    os.rename(real, moved)
    os.symlink(moved, real)
    with pytest.raises(sel.StoreSelectionError, match="regular file|symlink"):
        _select(root, registry)


def test_f_a_newer_store_in_the_same_directory_is_never_chosen(tmp_path):
    root, registry, records = build(tmp_path)
    newer = root / "store" / "pregame-newer.jsonl"
    cap.CaptureStore(newer).append_many([records[0]])
    os.utime(newer, (2_000_000_000, 2_000_000_000))
    chosen = _select(root, registry)
    assert chosen.provenance["path"].endswith("store/pregame.jsonl") and len(chosen.records) == len(records)
    source = inspect.getsource(sel)
    for token in ("glob(", "listdir(", "scandir(", "iterdir(", "getmtime", "st_mtime", "sorted(Path"):
        assert token not in source


# ---------------------------------------------------------------- G. duplicate prediction prevention

def test_g_duplicate_forecasts_cannot_enter_one_evaluation(tmp_path):
    root, registry, records = build(tmp_path, shadow=False)
    path = root / "store" / "pregame.jsonl"
    rerun = _identity({**copy.deepcopy(records[0]), "prediction_created_at": "2026-12-28T22:50:00+00:00"})
    _write_chain(path, records + [rerun])                    # same idempotency key, different prediction id
    with pytest.raises(sel.StoreSelectionError, match="duplicate"):
        _select(root, _reregister(registry, path, count=len(records) + 1))
    second = copy.deepcopy(records[0])
    second.update({"evidence_cutoff": "2026-12-28T22:41:00+00:00"})
    second = _identity(second)                               # different key, same (model, player, game)
    _write_chain(path, records + [second])
    with pytest.raises(sel.StoreSelectionError, match="duplicate"):
        _select(root, _reregister(registry, path, count=len(records) + 1))


# ---------------------------------------------------------------- H. corrupt store rejection

def test_h_missing_modified_truncated_or_tampered_store_fails_closed(tmp_path):
    root, registry, records = build(tmp_path)
    path = root / "store" / "pregame.jsonl"
    data = path.read_bytes()
    tampered_bytes = data.replace(b'"expected_minutes":null', b'"expected_minutes":1.0', 1)
    assert tampered_bytes != data
    path.write_bytes(tampered_bytes)
    with pytest.raises(sel.StoreSelectionError, match="sha256"):
        _select(root, registry)
    with pytest.raises(sel.StoreSelectionError, match="chain|checksum|verify"):
        _select(root, _reregister(registry, path))           # registry updated to the corrupt bytes: chain fails
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(sel.StoreSelectionError):
        _select(root, _reregister(registry, path))
    path.unlink()
    with pytest.raises(sel.StoreSelectionError, match="missing|not found|No such"):
        _select(root, registry)


def test_h_a_record_that_fails_capture_validation_is_rejected(tmp_path):
    root, registry, records = build(tmp_path, shadow=False)
    path = root / "store" / "pregame.jsonl"
    tampered = copy.deepcopy(records)
    tampered[0]["classification"] = cap.SHADOW_PREDICTION    # relabelled: its own timestamps give GENUINE
    _write_chain(path, tampered)
    with pytest.raises(sel.StoreSelectionError, match="record"):
        _select(root, _reregister(registry, path))


def test_h_count_and_head_must_match_the_registry(tmp_path):
    root, registry, records = build(tmp_path)
    path = root / "store" / "pregame.jsonl"
    with pytest.raises(sel.StoreSelectionError, match="count"):
        _select(root, _reregister(registry, path, count=len(records) - 1))
    with pytest.raises(sel.StoreSelectionError, match="head"):
        _select(root, _reregister(registry, path, head_last_sha256="0" * 64))


# ---------------------------------------------------------------- I. no silent store fallback

def test_i_no_silent_fallback_to_another_store(tmp_path):
    root, registry, records = build(tmp_path)
    backup = root / "backup" / "pregame.jsonl"
    cap.CaptureStore(backup).append_many(records)
    fallback = sel.ApprovedStore(**{**registry["synthetic-store"].__dict__, "store_id": "backup-store",
        "relative_path": "backup/pregame.jsonl"})
    both = {**registry, "backup-store": fallback}
    (root / "store" / "pregame.jsonl").unlink()
    with pytest.raises(sel.StoreSelectionError) as err:
        _select(root, both)
    assert "synthetic-store" in str(err.value) and "backup" not in str(err.value)
    assert not hasattr(sel, "select_latest") and not hasattr(sel, "select_any")


# ---------------------------------------------------------------- J. model artifact identity

def test_j_record_artifact_versions_must_match_the_verified_artifacts(tmp_path):
    root, registry, _ = build(tmp_path)
    chosen = _select(root, registry)
    assert set(chosen.provenance["artifacts"]) == {"A", "B"}
    assert chosen.provenance["by_model"] == {"A": {cap.GENUINE_PREGAME: chosen.provenance["count"] // 2},
        "B": {cap.SHADOW_PREDICTION: chosen.provenance["count"] // 2}}
    adoc = json.loads((root / "artifacts" / registry["synthetic-store"].artifacts["A"]).read_text())
    adoc["parameters"] = {"k": 99}                            # content changed after writing: checksum fails
    (root / "artifacts" / registry["synthetic-store"].artifacts["A"]).write_text(json.dumps(adoc))
    with pytest.raises(sel.StoreSelectionError, match="artifact"):
        _select(root, registry)


def test_j_other_artifact_version_or_model_version_is_rejected(tmp_path):
    root, registry, _ = build(tmp_path)
    # a valid, checksum-correct artifact of another version: the records' artifact version no longer matches it
    name = art.write_artifact(root / "artifacts", _artifact("A", "waiver-season-blend-phase8-other", 7)).name
    swapped = _reregister(registry, root / "store" / "pregame.jsonl",
        artifacts={**registry["synthetic-store"].artifacts, "A": name})
    with pytest.raises(sel.StoreSelectionError, match="artifact"):
        _select(root, swapped)


def test_j_model_a_and_shadow_models_stay_separately_identified(tmp_path):
    root, registry, records = build(tmp_path, shadow=False)
    path = root / "store" / "pregame.jsonl"
    wrong = copy.deepcopy(records)
    wrong[0].update({"role": cap.CHALLENGER_ROLE, "classification": cap.SHADOW_PREDICTION})
    _write_chain(path, [_identity(wrong[0])] + records[1:])   # Model A recorded as a shadow prediction
    with pytest.raises(sel.StoreSelectionError, match="champion|Model A"):
        _select(root, _reregister(registry, path))
    renamed = copy.deepcopy(records)
    renamed[0]["model_version"] = "waiver-season-blend-phase9"
    _write_chain(path, [_identity(renamed[0])] + records[1:])
    with pytest.raises(sel.StoreSelectionError, match="model_version"):
        _select(root, _reregister(registry, path))
