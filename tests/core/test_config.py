from pathlib import Path

import pytest
from pydantic import Field, ValidationError

from core import config as config_module
from core.config import (
    AppEnv,
    BaseAppSettings,
    DevSettings,
    DiscordConfig,
    ProdSettings,
    TestSettings,
    get_settings,
)


@pytest.fixture(autouse=True)
def _isolate_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """各テストを開発者の .env と get_settings のキャッシュから切り離す。

    .env はカレントディレクトリから読まれるため、.env のない一時ディレクトリに移動する。
    キャッシュをクリアしないと、APP_ENV の切り替えが反映されない。

    Args:
        monkeypatch (pytest.MonkeyPatch): カレントディレクトリを一時的に移動するための pytest フィクスチャ。
        tmp_path (Path): テストごとの一時ディレクトリ。
    """
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()


def test_test_env_returns_test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """APP_ENV=test の場合に TestSettings が返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("APP_ENV", "test")
    s = get_settings()
    assert isinstance(s, TestSettings)
    assert s.app_env is AppEnv.TEST
    assert s.log.console_level == "DEBUG"
    assert s.log.file_path == Path("test.log")


def test_development_env_returns_dev_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """APP_ENV=development の場合に DevSettings が返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("APP_ENV", "development")
    s = get_settings()
    assert isinstance(s, DevSettings)
    assert s.log.console_level == "DEBUG"


def test_production_env_returns_prod_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """APP_ENV=production の場合に ProdSettings が返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("APP_ENV", "production")
    s = get_settings()
    assert isinstance(s, ProdSettings)
    assert s.log.console_level == "INFO"
    assert s.log.file_level == "WARNING"


def test_module_level_settings_is_test_settings() -> None:
    """モジュールロード時に作成される settings がテスト用設定となっていることを確認する。

    conftest.py で APP_ENV=test を設定しているため TestSettings になる想定。
    """
    assert isinstance(config_module.settings, TestSettings)


def test_base_defaults() -> None:
    """BaseAppSettings のログ関連の既定値が想定どおりであることを確認する。"""
    base = BaseAppSettings(app_env=AppEnv.DEVELOPMENT)
    assert base.log.dir_path == Path("logs")
    assert base.log.backup_count == 30


def test_production_nested_override_keeps_other_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """production で console_level だけ上書きしても file_level が既定値のままであることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__CONSOLE_LEVEL", "DEBUG")
    monkeypatch.delenv("LOG__FILE_LEVEL", raising=False)
    s = ProdSettings(_env_file=None)
    assert s.log.console_level == "DEBUG"
    assert s.log.file_level == "WARNING"


def test_invalid_log_level_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """存在しないログレベルを指定すると ValidationError になることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__CONSOLE_LEVEL", "VERBOSE")
    with pytest.raises(ValidationError):
        BaseAppSettings(_env_file=None)


def test_missing_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """DISCORD__TOKEN がないと ValidationError になることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.delenv("DISCORD__TOKEN")
    monkeypatch.delenv("DISCORD__DEV_GUILD_ID", raising=False)
    with pytest.raises(ValidationError, match="token"):
        BaseAppSettings(_env_file=None)


def test_empty_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """DISCORD__TOKEN が空文字のとき ValidationError になることを確認する。

    .env.example をコピーしただけの状態で Discord に接続しにいくのを防ぐ。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("DISCORD__TOKEN", "")
    with pytest.raises(ValidationError, match="token"):
        BaseAppSettings(_env_file=None)


def test_validation_error_does_not_show_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Discord の設定に不備があっても、エラーメッセージにトークンが含まれないことを確認する。

    必須項目が欠けたときの missing エラーは、既定ではグループ全体の入力値を表示する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """

    class DiscordConfigWithChannel(DiscordConfig):
        """必須項目を追加した Discord 設定。"""

        channel_id: int

    class SettingsWithChannel(BaseAppSettings):
        """必須項目が増えた Discord 設定を持つ設定。"""

        discord: DiscordConfigWithChannel = Field(default_factory=DiscordConfigWithChannel)

    monkeypatch.setenv("DISCORD__TOKEN", "secret-token-value")
    with pytest.raises(ValidationError, match="channel_id") as exc_info:
        SettingsWithChannel(_env_file=None)
    assert "secret-token-value" not in str(exc_info.value)


def test_dev_guild_id_defaults_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """dev_guild_id の既定値が None であることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.delenv("DISCORD__DEV_GUILD_ID", raising=False)
    s = BaseAppSettings(_env_file=None)
    assert s.discord.dev_guild_id is None
