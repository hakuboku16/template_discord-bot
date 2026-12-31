from pathlib import Path
from types import ModuleType

import pytest
from pydantic import Field, ValidationError

from core import config as config_module
from core.config import (
    AppEnv,
    BaseAppSettings,
    DevSettings,
    DiscordConfig,
    ProdLogConfig,
    ProdSettings,
    TestSettings,
    load_settings,
)


@pytest.fixture(autouse=True)
def _isolate_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """各テストを開発者の .env から切り離す。

    .env はカレントディレクトリから読まれるため、.env のない一時ディレクトリに移動する。

    Args:
        monkeypatch (pytest.MonkeyPatch): カレントディレクトリを一時的に移動するための pytest フィクスチャ。
        tmp_path (Path): テストごとの一時ディレクトリ。
    """
    monkeypatch.chdir(tmp_path)


def test_test_env_returns_test_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """APP_ENV=test の場合に TestSettings が返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("APP_ENV", "test")
    s = load_settings()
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
    s = load_settings()
    assert isinstance(s, DevSettings)
    assert s.log.console_level == "DEBUG"


def test_production_env_returns_prod_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """APP_ENV=production の場合に ProdSettings が返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("APP_ENV", "production")
    s = load_settings()
    assert isinstance(s, ProdSettings)
    assert s.log.console_level == "INFO"
    assert s.log.file_level == "WARNING"


def test_first_line_of_env_file_with_bom_is_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BOM 付きの .env でも、1行目の設定が無視されずに読み込まれることを確認する。

    無視されると、本番環境のつもりで開発環境の設定のまま動いてしまう。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    Path(".env").write_text("APP_ENV=production\n", encoding="utf-8-sig")
    monkeypatch.delenv("APP_ENV")
    assert isinstance(load_settings(), ProdSettings)


def test_setting_added_only_to_prod_is_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """本番環境の設定クラスにだけ追加した項目を、環境変数から読み込めることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数と設定クラスの対応を一時的に差し替えるための pytest フィクスチャ。
    """

    class ProdLogConfigWithWebhook(ProdLogConfig):
        """項目を追加した本番環境向けのログ設定。"""

        webhook: str = ""

    class ProdSettingsWithWebhook(ProdSettings):
        """項目が増えたログ設定を持つ本番環境向けの設定。"""

        log: ProdLogConfigWithWebhook = Field(
            default_factory=lambda: ProdLogConfigWithWebhook.model_validate({})
        )

    monkeypatch.setitem(
        config_module._SETTINGS_BY_ENV, AppEnv.PRODUCTION, ProdSettingsWithWebhook
    )
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOG__WEBHOOK", "x")
    s = load_settings()
    assert isinstance(s, ProdSettingsWithWebhook)
    assert s.log.webhook == "x"


def test_module_level_settings_is_test_settings() -> None:
    """モジュールロード時に作成される settings がテスト用設定となっていることを確認する。

    conftest.py で APP_ENV=test を設定しているため TestSettings になる想定。
    """
    assert isinstance(config_module.settings, TestSettings)


def test_required_item_added_to_log_config_is_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """LogConfig に必須項目を追加しても、環境変数に値があれば import できることを確認する。

    クラス定義時に既定値を作ると、環境変数を読む前に検証され、import だけで失敗する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    source = Path(config_module.__file__).read_text(encoding="utf-8")
    header = "class LogConfig(BaseModel):\n"
    assert header in source
    source = source.replace(header, f"{header}    required_item: int\n")

    monkeypatch.setenv("LOG__REQUIRED_ITEM", "1")
    module = ModuleType("config_with_required_item")
    # 実行するのはこのリポジトリの config.py だけで、外部の入力は混ざらない
    exec(source, module.__dict__)  # noqa: S102
    assert module.settings.log.required_item == 1


def test_base_defaults() -> None:
    """BaseAppSettings のログ関連の既定値が想定どおりであることを確認する。"""
    base = BaseAppSettings(app_env=AppEnv.DEVELOPMENT)
    assert base.log.dir_path == Path("logs")
    assert base.log.max_bytes == 10 * 1024 * 1024
    assert base.log.backup_count == 5


def test_production_nested_override_keeps_other_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """production で console_level だけ上書きしても file_level が既定値のままであることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__CONSOLE_LEVEL", "DEBUG")
    monkeypatch.delenv("LOG__FILE_LEVEL", raising=False)
    s = ProdSettings()
    assert s.log.console_level == "DEBUG"
    assert s.log.file_level == "WARNING"


def test_invalid_log_level_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """存在しないログレベルを指定すると ValidationError になることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__CONSOLE_LEVEL", "VERBOSE")
    with pytest.raises(ValidationError):
        BaseAppSettings()


@pytest.mark.parametrize("name", ["LOG__MAX_BYTES", "LOG__BACKUP_COUNT"])
def test_zero_log_size_limit_raises(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """ログファイルの上限に 0 を指定すると ValidationError になることを確認する。

    0 を通すとファイルが切り替わらず、際限なく大きくなる。

    Args:
        name (str): 0 を指定する環境変数の名前。
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv(name, "0")
    with pytest.raises(ValidationError, match="greater than or equal to 1"):
        BaseAppSettings()


def test_log_dir_path_can_be_disabled_by_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """環境変数で LOG__DIR_PATH=None を指定すると、dir_path が None になることを確認する。

    文字列のまま扱うと、"None" という名前のフォルダにログが出力される。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__DIR_PATH", "None")
    assert BaseAppSettings().log.dir_path is None


def test_log_dir_path_can_be_disabled_by_env_file() -> None:
    """.env に LOG__DIR_PATH=None と書くと、dir_path が None になることを確認する。"""
    Path(".env").write_text("LOG__DIR_PATH=None\n", encoding="utf-8")
    assert BaseAppSettings().log.dir_path is None


@pytest.mark.parametrize("host", ["discord.com", "ptb.discord.com"])
def test_error_webhook_url_is_loaded(
    host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """環境変数に書いた Webhook の URL を読み込めることを確認する。

    テスト版のアプリで発行した URL は、ホスト名が ptb.discord.com などになる。

    Args:
        host (str): Webhook の URL のホスト名。
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    url = f"https://{host}/api/webhooks/1/secret-token"
    monkeypatch.setenv("LOG__ERROR_WEBHOOK_URL", url)
    loaded = BaseAppSettings().log.error_webhook_url
    assert loaded is not None
    assert loaded.get_secret_value() == url


@pytest.mark.parametrize(
    "url",
    [
        "https://discord.com/channels/1/secret-token",
        "http://discord.com/api/webhooks/1/secret-token",
        "https://discord.com/api/webhooks/1/secret-token extra",
        "https://discord.com/api/webhooks/123456",
    ],
    ids=["channel_url", "not_https", "contains_space", "missing_token"],
)
def test_invalid_error_webhook_url_raises(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Webhook ではない URL を指定すると、URL を表示せずに ValidationError になることを確認する。

    通してしまうと、最初のエラーが起きるまで、通知が届かないことに気づけない。

    Args:
        url (str): 間違えて指定した URL。
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("LOG__ERROR_WEBHOOK_URL", url)
    with pytest.raises(ValidationError, match="error_webhook_url") as exc_info:
        BaseAppSettings()
    assert "must be a Discord webhook URL" in str(exc_info.value)
    assert "secret-token" not in str(exc_info.value)


def test_missing_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """DISCORD__TOKEN がないと ValidationError になることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.delenv("DISCORD__TOKEN")
    monkeypatch.delenv("DISCORD__DEV_GUILD_ID", raising=False)
    with pytest.raises(ValidationError, match="token"):
        BaseAppSettings()


def test_empty_token_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """DISCORD__TOKEN が空文字のとき ValidationError になることを確認する。

    .env.example をコピーしただけの状態で Discord に接続しにいくのを防ぐ。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("DISCORD__TOKEN", "")
    with pytest.raises(ValidationError, match="token"):
        BaseAppSettings()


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

        discord: DiscordConfigWithChannel = Field(
            default_factory=lambda: DiscordConfigWithChannel.model_validate({})
        )

    monkeypatch.setenv("DISCORD__TOKEN", "secret-token-value")
    with pytest.raises(ValidationError, match="channel_id") as exc_info:
        SettingsWithChannel()
    assert "secret-token-value" not in str(exc_info.value)


@pytest.mark.parametrize("name", ["DISCORD__DEV_GUILDID", "LOG__CONSOL_LEVEL"])
def test_unknown_setting_name_raises(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """設定名を書き間違えたとき、無視されずに ValidationError になることを確認する。

    無視されると、開発用ギルドを指定したつもりで全サーバーに同期してしまう。

    Args:
        name (str): 書き間違えた環境変数の名前。
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv(name, "123")
    with pytest.raises(ValidationError, match=name.split("__")[1].lower()):
        BaseAppSettings()


def test_dev_guild_id_defaults_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """dev_guild_id の既定値が None であることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.delenv("DISCORD__DEV_GUILD_ID", raising=False)
    s = BaseAppSettings()
    assert s.discord.dev_guild_id is None


def test_empty_optional_values_fall_back_to_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """任意の項目を空欄にしたとき、未設定として扱われ既定値になることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 環境変数を一時的に差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setenv("DISCORD__DEV_GUILD_ID", "")
    monkeypatch.setenv("LOG__CONSOLE_LEVEL", "")
    s = BaseAppSettings()
    assert s.discord.dev_guild_id is None
    assert s.log.console_level == "DEBUG"
