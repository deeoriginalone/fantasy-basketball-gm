"""V2.3.3.2 safety (owner adversarial cases AD, AE, AF, AG, AH; owner section 4 NOT AUTHORIZED list).

Static scans of every new V2.3.3.2 module plus byte pins of the files whose behaviour must not change (Model A,
ranking, waiver gate, lineup optimizer, canonical NBA game status/eligibility, migrations, the 04a champion rules and
the pre-registered error-intelligence framework).
"""

import hashlib
import pathlib
import re

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
APP = BACKEND / "app"
NEW_MODULES = ("v2332_completeness", "v2332_evaluation", "v2332_store_audit", "v2332_capture_schema", "v2332_cli")
# sha256 at the V2.3.3.2 baseline (qa-work/v2332-genuine-evaluation/baseline + HEAD b3c8aa8).
PINNED = {
    "app/features/waivers/production.py": "49ba5dfd0dd56128c9453f9ec0616ceb893168340c2b88dcdaad36f2356b5f16",
    "app/features/waivers/service.py": "17abd170fa3e5208ea98777e692319c144d1f1415960dfd977be28cc2caf7bc7",
    "app/features/waivers/transaction_gate.py": "3738acea50b2a034a7917daa122473ca5aa387b8896f78f6d29c2cd0795dcb5b",
    "app/features/lineup/optimizer.py": "378155f0f1d24ffb561e808a6e6c87a7533daf015e3bd5f4599dd64ab8115c07",
    "app/services/nba/game_status.py": "906d018669c954ebe84dbd86e3795a3f96de3419f62d2d73149cef9b3670fd8c",
    "app/services/nba/game_eligibility.py": "0db8514ffd4d844650803975d801149a0ad91e23fb5f24d5935d51a9c390af30",
    "app/core/migrations.py": "86264929bf564dffdfe98bcffa18f7bb0e21a74d58a3dd523a736716a1526fa4",
    "app/learning/champion.py": "723d3081aff487a53859361fac1d220e2b9bccb2a2c4c0fc74da4770ada39d58",
    "app/learning/error_intelligence.py": "6a6292e1728a65ab13abd9e8c7113ed5b9ee6ee03708cd6377df214a79f9d279",
}


def _code(name):
    text = re.sub(r'"""[\s\S]*?"""', "", (APP / "learning" / f"{name}.py").read_text())
    return re.sub(r"#.*", "", text)


@pytest.mark.parametrize("relative,expected", sorted(PINNED.items()))
def test_ad_model_a_ranking_gates_optimizer_rules_and_migrations_are_byte_identical(relative, expected):
    assert hashlib.sha256((BACKEND / relative).read_bytes()).hexdigest() == expected


def test_af_migrations_unchanged_and_new_modules_not_imported_by_the_app():
    from app.core import migrations
    assert [key[:4] for key in migrations.MIGRATIONS] == ["0001", "0002", "0003", "0004", "0005", "0006"]
    for path in APP.rglob("*.py"):
        if path.parent.name == "learning":
            continue
        text = path.read_text()
        assert "v2332_" not in text, path


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ae_no_provider_refresh_or_import_endpoint(name):
    code = _code(name)
    for token in ("app.services.yahoo", "app.services.nba.client", "app.services.nba.importer", "nba_api",
            "waivers.refresh", "fetch_nba_data", "persist_nba_data", "YahooFantasyClient", "import_manager_leagues",
            "httpx", "requests", "urllib", "aiohttp", "socket", "/api/v1/"):
        assert token not in code, (name, token)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_af_no_database_access(name):
    code = _code(name)
    for token in ("AsyncSession", "create_async_engine", "create_engine", "SessionFactory", "sqlalchemy",
            "psycopg", "asyncpg", ".execute(", ".commit(", "DATABASE_URL", "INSERT ", "UPDATE ", "DELETE "):
        assert token not in code, (name, token)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ag_no_yahoo_transaction_or_lineup_write(name):
    code = _code(name)
    assert not re.search(r"\.(post|put|patch|delete)\(|/transactions|roster/players|add_drop|submit_|oauth", code,
        re.IGNORECASE), name


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ah_no_git_or_shell(name):
    code = _code(name)
    for token in ("subprocess", "os.system", "popen", "Popen", "\"git", "'git", "shutil"):
        assert token not in code, (name, token)


@pytest.mark.parametrize("name", NEW_MODULES)
def test_ad_no_promotion_or_artifact_write(name):
    code = _code(name)
    for token in ("promote(", "set_champion", "write_artifact", "champion_changed\": True", "champion_changed=True"):
        assert token not in code, (name, token)
