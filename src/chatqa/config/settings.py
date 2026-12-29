"""Run-time settings: environment variables and the local, git-ignored ``.env`` file.

Secrets (API keys, tokens) are only ever read from here, never from profiles or code.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Platform(StrEnum):
    WEB = "web"
    ANDROID = "android"
    IOS = "ios"
    API = "api"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- what to test ---
    profile: str = Field("mockbot", alias="CHATBOT_PROFILE")
    profiles_dir: Path | None = Field(None, alias="CHATBOT_PROFILES_DIR")
    platform: Platform = Field(Platform.WEB, alias="CHATQA_PLATFORM")
    env: str = Field("local", alias="CHATQA_ENV")
    browser: str = Field("chromium", alias="CHATQA_BROWSER")
    headless: bool = Field(True, alias="CHATQA_HEADLESS")
    device_cloud: str = Field("none", alias="CHATQA_DEVICE_CLOUD")
    appium_server_url: str = Field("http://127.0.0.1:4723", alias="APPIUM_SERVER_URL")
    # JSON merged over the profile's Appium capabilities: use the device you have without editing the profile
    device_caps: dict[str, Any] = Field(default_factory=dict, alias="CHATQA_DEVICE_CAPS")
    reports_dir: Path = Field(PROJECT_ROOT / "reports", alias="CHATQA_REPORTS_DIR")

    # --- evaluators ---
    anthropic_api_key: SecretStr | None = Field(None, alias="ANTHROPIC_API_KEY")
    judge_model: str = Field("claude-opus-5-5", alias="CHATQA_JUDGE_MODEL")
    embeddings_backend: str = Field("auto", alias="CHATQA_EMBEDDINGS_BACKEND")

    # --- integrations (all off by default) ---
    testrail_enabled: bool = Field(False, alias="CHATQA_TESTRAIL_ENABLED")
    testrail_url: str = Field("", alias="TESTRAIL_URL")
    testrail_user: str = Field("", alias="TESTRAIL_USER")
    testrail_api_key: SecretStr | None = Field(None, alias="TESTRAIL_API_KEY")
    testrail_project_id: int | None = Field(None, alias="TESTRAIL_PROJECT_ID")
    testrail_suite_id: int | None = Field(None, alias="TESTRAIL_SUITE_ID")

    jira_enabled: bool = Field(False, alias="CHATQA_JIRA_ENABLED")
    jira_url: str = Field("", alias="JIRA_URL")
    jira_user: str = Field("", alias="JIRA_USER")
    jira_api_token: SecretStr | None = Field(None, alias="JIRA_API_TOKEN")
    jira_project_key: str = Field("", alias="JIRA_PROJECT_KEY")

    gchat_enabled: bool = Field(False, alias="CHATQA_GCHAT_ENABLED")
    gchat_webhook_url: SecretStr | None = Field(None, alias="GCHAT_WEBHOOK_URL")

    browserstack_username: str = Field("", alias="BROWSERSTACK_USERNAME")
    browserstack_access_key: SecretStr | None = Field(None, alias="BROWSERSTACK_ACCESS_KEY")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    # profiles name environment variables for their own secrets (api.headers_from_env, web.basic_auth_env):
    # put .env into the environment so those are found too. Real environment variables win.
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings()
