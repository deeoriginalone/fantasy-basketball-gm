"""V2.3.2 frozen dataset: exact Yahoo scoring (A), missing inputs (B), game identity (C), duplicates (D)."""

from datetime import date

import pytest

from v232_fixtures import SCORING, extract, fp_stats, game, log, prior, stats

from app.learning import dataset as ds


D1, D2, D3 = date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 4)


def _basic():
    g1, g2, g3 = game(1, D1, "T1", "T2"), game(2, D2, "T1", "T3"), game(3, D3, "T2", "T1")
    logs = [log("P1", g1, "T1", stats(pts=20, reb=10, ast=5, stl=2, blk=1, tov=3, minutes=34)),
        log("P1", g2, "T1", fp_stats(12, 20)), log("P1", g3, "T1", fp_stats(30, 31)),
        log("P2", g1, "T2", fp_stats(8, 15))]
    return extract([g1, g2, g3], logs, [prior("P1", 25.0)])


def test_a_exact_yahoo_scoring_uses_saved_modifiers_through_production():
    data = ds.build_dataset(_basic())
    assert data.fields == {"PTS": 1.0, "REB": 1.2, "AST": 1.5, "BLK": 3.0, "STL": 3.0, "TOV": -1.0}
    row = next(r for r in data.rows if r.player_id == "P1" and r.game_date == D1)
    # 20 + 1.2*10 + 1.5*5 + 3*2 + 3*1 - 3 = 45.5 (independent arithmetic)
    assert row.fp == pytest.approx(45.5, abs=1e-12)
    assert row.minutes == 34


def test_a_scoring_formula_is_the_canonical_production_function(monkeypatch):
    calls = []
    from app.features.waivers import production as canonical
    original = canonical.production

    def spy(stats_, fields):
        calls.append(fields)
        return original(stats_, fields)
    monkeypatch.setattr(canonical, "production", spy)
    ds.build_dataset(_basic())
    assert calls, "dataset must score through app.features.waivers.production.production"


def test_a_changed_saved_modifiers_change_fp():
    scoring = {**SCORING, "categories": [dict(c, value=2) if c["name"] == "PTS" else c for c in SCORING["categories"]]}
    data = ds.build_dataset({**_basic(), "league_settings": [{"league_key": "478.l.50505", "scoring_settings": scoring,
        "roster_positions": [], "imported_at": "2026-12-28T00:00:00+00:00"}]})
    row = next(r for r in data.rows if r.player_id == "P1" and r.game_date == D2)
    assert row.fp == 24


def test_b_missing_scoring_input_is_never_zero_filled():
    g1 = game(1, D1, "T1", "T2")
    payload = stats(pts=10, reb=2)
    del payload["STL"]
    data = ds.build_dataset(extract([g1], [log("P1", g1, "T1", payload)]))
    row = data.rows[0]
    assert row.fp is None
    assert data.exclusions["missing_scoring_input"] == 1


def test_b_unsupported_scoring_settings_block_the_dataset():
    with pytest.raises(ds.DatasetError):
        ds.build_dataset(extract([], [], scoring={"scoring_type": "head", "categories": SCORING["categories"]}))


def test_c_game_identity_rules_and_exclusion_counts():
    g1 = game(1, D1, "T1", "T2")
    pre = game(9, date(2026, 10, 10), "T1", "T2", digit="1")
    cup = game(8, D2, "T1", "T2", digit="6")
    live = game(2, D2, "T1", "T3", status="7:30 pm ET")
    logs = [log("P1", g1, "T1", fp_stats(10)),
        log("P2", pre, "T1", fp_stats(10), season_type="Pre Season"),
        log("P3", cup, "T1", fp_stats(10)),
        log("P4", live, "T1", fp_stats(10)),
        log("P5", g1, "T9", fp_stats(10)),
        log("P6", g1, "T2", fp_stats(10), game_date="2026-11-02"),
        {**log("P7", g1, "T1", fp_stats(10)), "game_id": "0022699999"}]
    data = ds.build_dataset(extract([g1, pre, cup, live], logs))
    assert [r.player_id for r in data.rows] == ["P1"]
    assert data.exclusions["preseason_or_non_counting"] == 2
    assert data.exclusions["non_final_game"] == 1
    assert data.exclusions["team_not_in_game"] == 1
    assert data.exclusions["game_date_mismatch"] == 1
    assert data.exclusions["unknown_game"] == 1
    row = data.rows[0]
    assert (row.opponent_id, row.home) == ("T2", True)


def test_c_rest_days_and_back_to_back_from_schedule():
    data = ds.build_dataset(_basic())
    by_date = {r.game_date: r for r in data.rows if r.player_id == "P1"}
    assert by_date[D1].rest_days is None and by_date[D1].back_to_back is False
    assert by_date[D2].rest_days == 0 and by_date[D2].back_to_back is True
    assert by_date[D3].rest_days == 1 and by_date[D3].back_to_back is False
    assert by_date[D3].home is False and by_date[D3].opponent_id == "T2"


def test_d_duplicate_player_game_rows_are_rejected():
    g1 = game(1, D1, "T1", "T2")
    with pytest.raises(ds.DatasetError, match="duplicate"):
        ds.build_dataset(extract([g1], [log("P1", g1, "T1", fp_stats(10)), log("P1", g1, "T1", fp_stats(11))]))


def test_d_duplicate_game_records_are_rejected():
    g1 = game(1, D1, "T1", "T2")
    with pytest.raises(ds.DatasetError, match="duplicate"):
        ds.build_dataset(extract([g1, dict(g1, game_date="2026-11-02")], []))


def test_prior_season_is_production_of_previous_season_only():
    data = ds.build_dataset(_basic())
    assert data.prior["P1"].fpg == 25.0 and data.prior["P1"].mpg == 30.0
    leaky = _basic()
    leaky["prior_stats"].append({**prior("P2", 99.0), "season": "2026-27"})
    assert "P2" not in ds.build_dataset(leaky).prior


def test_input_version_is_a_stable_content_hash():
    assert ds.build_dataset(_basic()).input_version == ds.build_dataset(_basic()).input_version
    other = _basic()
    other["logs"][1]["stats_payload"]["PTS"] = 13
    assert ds.build_dataset(other).input_version != ds.build_dataset(_basic()).input_version


def test_load_extract_reads_directory_and_gzip_bundle(tmp_path):
    import gzip
    import json
    source = _basic()
    folder = tmp_path / "raw"
    folder.mkdir()
    for name, rows in source.items():
        (folder / f"{name}.json").write_text(json.dumps(rows))
    bundle = tmp_path / "x.json.gz"
    bundle.write_bytes(gzip.compress(json.dumps(source).encode()))
    assert ds.load_extract(folder) == source == ds.load_extract(bundle)
