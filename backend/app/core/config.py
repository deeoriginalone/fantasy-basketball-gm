from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+asyncpg://fantasy_gm:fantasy_gm@localhost:5432/fantasy_gm"
    yahoo_client_id: str = ""
    yahoo_client_secret: str = ""
    yahoo_redirect_uri: str = "http://localhost:8000/api/v1/yahoo/oauth/callback"
    oauth_state_secret: str = ""
    token_encryption_key: str = ""
    waiver_manager_team_key: str = Field(default="478.l.50505.t.9", min_length=1)
    # V2.3.2 Phase O: optional read-only directory holding the offline model-performance.json summary.
    learning_report_dir: str = ""
    # V2.3.3.5 Daily Matchup refresh controls: off by default; a POST also requires a fresh, restore-validated
    # backup manifest written by scripts/refresh-backup-readiness.sh (path never exposed to clients).
    matchup_refresh_enabled: bool = False
    refresh_backup_manifest_path: str = ""
    # Fix Round 1 (F1): finite, positive and at most one week; NaN/inf would otherwise bypass the age check.
    refresh_backup_max_age_hours: float = Field(default=12.0, gt=0, le=168, allow_inf_nan=False)
    # V2.3.3.5A owner authorization for provider-calling writes (off/unconfigured by default = fail closed).
    # The secret is never logged or returned (repr=False); the origin must be an exact https scheme://host[:port].
    owner_secret: str = Field(default="", repr=False,
        validation_alias=AliasChoices("owner_secret", "FBGM_OWNER_SECRET"))
    owner_origin: str = Field(default="", validation_alias=AliasChoices("owner_origin", "FBGM_OWNER_ORIGIN"))
    owner_allow_insecure_preview: bool = Field(default=False,
        validation_alias=AliasChoices("owner_allow_insecure_preview", "FBGM_OWNER_ALLOW_INSECURE_PREVIEW"))
    # V2.3.3.5A personal-use access. Strings on purpose: an invalid value must make the mode "not configured"
    # (fail closed at request time), never crash startup. Validation lives in app/core/owner_auth.py.
    access_mode: str = Field(default="", validation_alias=AliasChoices("access_mode", "FBGM_ACCESS_MODE"))
    private_client_cidrs: str = Field(default="",
        validation_alias=AliasChoices("private_client_cidrs", "FBGM_PRIVATE_CLIENT_CIDRS"))
    trusted_proxy_cidrs: str = Field(default="",
        validation_alias=AliasChoices("trusted_proxy_cidrs", "FBGM_TRUSTED_PROXY_CIDRS"))
    trusted_proxy_hops: str = Field(default="0",
        validation_alias=AliasChoices("trusted_proxy_hops", "FBGM_TRUSTED_PROXY_HOPS"))
    # V2.3.3.5A preview-only deterministic providers (no network); refused at startup when any credential is set.
    synthetic_providers: bool = Field(default=False,
        validation_alias=AliasChoices("synthetic_providers", "FBGM_SYNTHETIC_PROVIDERS"))
    synthetic_scenario: str = Field(default="ok",
        validation_alias=AliasChoices("synthetic_scenario", "FBGM_SYNTHETIC_SCENARIO"))
    waiver_weights: dict[str, float] = {
        "roster_fit": 0.35,
        "player_value": 0.25,
        "opportunity": 0.15,
        "schedule": 0.15,
        "acquisition_value": 0.10,
    }

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()