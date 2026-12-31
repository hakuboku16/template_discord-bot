import re
from enum import Enum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(str, Enum):
    """アプリケーションの実行環境を表す列挙型。"""

    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class LogConfig(BaseModel):
    """ログ関連の設定グループ。"""

    # 既定では、環境変数の名前を書き間違えても無視され、設定が効いていないことに気づけない
    model_config = ConfigDict(extra="forbid")

    console_level: LogLevel = "DEBUG"
    file_level: LogLevel = "INFO"
    dir_path: Path | None = Path("logs")
    file_path: Path = Path("python.log")
    format: str = (
        "[%(asctime)s] %(levelname)s: [%(filename)s-%(lineno)d] --> %(message)s"
    )
    # どちらかが 0 だと RotatingFileHandler はファイルを切り替えず、際限なく大きくなる
    max_bytes: int = Field(default=10 * 1024 * 1024, ge=1)
    backup_count: int = Field(default=5, ge=1)
    error_webhook_url: SecretStr | None = None

    @field_validator("error_webhook_url")
    @classmethod
    def _check_error_webhook_url(cls, value: SecretStr | None) -> SecretStr | None:
        """Discord の Webhook の URL であることを確認する。

        チャンネルの URL などを貼り間違えると、最初のエラーが起きるまで、通知が届かないことに気づけない。

        Args:
            value (SecretStr | None): 設定された URL。

        Returns:
            SecretStr | None: 受け取った値そのまま。

        Raises:
            ValueError: Webhook の URL の形ではないとき。
        """
        if value is None:
            return None
        # テスト版のアプリで発行した URL は ptb.discord.com などになるため、ホスト名は確認しない
        # 空白を含む URL を通すと、送信に失敗したときのログに URL が出て、秘密情報が漏れる
        if not re.fullmatch(
            r"https://\S+/api/webhooks/\d+/\S+", value.get_secret_value()
        ):
            raise ValueError(
                "must be a Discord webhook URL (https://.../api/webhooks/<ID>/<token>)"
            )
        return value


class ProdLogConfig(LogConfig):
    """本番環境向けのログ設定。"""

    console_level: LogLevel = "INFO"
    file_level: LogLevel = "WARNING"


class TestLogConfig(LogConfig):
    """テスト環境向けのログ設定。"""

    # クラス名が "Test" で始まるため pytest が誤ってテストクラスとして収集しようとするのを抑止する。
    __test__ = False

    file_path: Path = Path("test.log")


class DiscordConfig(BaseModel):
    """Discord bot 関連の設定グループ。"""

    # 無視されると、DISCORD__DEV_GUILD_ID の書き間違いで全サーバーに同期してしまう
    model_config = ConfigDict(extra="forbid")

    # 空文字を通すと、.env.example をコピーしただけの状態で Discord に接続しにいってしまう
    token: SecretStr = Field(min_length=1)
    dev_guild_id: int | None = None


class _AppEnvSettings(BaseSettings):
    """設定クラスを選ぶために、APP_ENV だけを読み込む設定。

    BaseAppSettings で読み込むと、環境別のクラスにだけ追加した項目が未知の項目とみなされ、エラーになる。
    """

    app_env: AppEnv = AppEnv.DEVELOPMENT

    model_config = SettingsConfigDict(
        env_file=".env",
        # Windows PowerShell 5.1 などが付ける BOM があると、1行目の設定が黙って無視される
        env_file_encoding="utf-8-sig",
        extra="ignore",
        # 既定では、任意の項目を空欄にすると空文字が不正な値とみなされ、起動できない
        env_ignore_empty=True,
        # 既定では、必須項目が欠けたときのエラーにグループ全体の入力値が出て、トークンが漏れる
        hide_input_in_errors=True,
        # 既定では LOG__DIR_PATH=None が文字列とみなされ、None という名前のフォルダに出力される
        env_parse_none_str="None",
        # 例: LOG__CONSOLE_LEVEL="DEBUG" と環境変数をセットすると log.console_level が上書きされる
        env_nested_delimiter="__",
    )


class BaseAppSettings(_AppEnvSettings):
    """アプリ全体で共有する設定の基底クラス。

    設定項目はカテゴリごとの BaseModel に集約し、ネストして保持する。
    """

    # 単に必須にすると、未設定時のエラーに token の名前が出ず、原因が分からない
    # default_factory=DiscordConfig と書くと、型チェッカーが token の渡し忘れとみなす
    discord: DiscordConfig = Field(
        default_factory=lambda: DiscordConfig.model_validate({})
    )
    log: LogConfig = Field(default_factory=lambda: LogConfig.model_validate({}))
    # グループの追加手順は README の「設定の追加」を参照
    # DatabaseConfig() を既定値にすると、必須項目がある場合は環境変数を読む前に検証され、必ず失敗する


class DevSettings(BaseAppSettings):
    """開発環境向けの設定。"""


class TestSettings(BaseAppSettings):
    """テスト環境向けの設定。"""

    # クラス名が "Test" で始まるため pytest が誤ってテストクラスとして収集しようとするのを抑止する。
    __test__ = False

    log: TestLogConfig = Field(default_factory=lambda: TestLogConfig.model_validate({}))


class ProdSettings(BaseAppSettings):
    """本番環境向けの設定。"""

    log: ProdLogConfig = Field(default_factory=lambda: ProdLogConfig.model_validate({}))


_SETTINGS_BY_ENV: dict[AppEnv, type[BaseAppSettings]] = {
    AppEnv.DEVELOPMENT: DevSettings,
    AppEnv.TEST: TestSettings,
    AppEnv.PRODUCTION: ProdSettings,
}


def load_settings() -> BaseAppSettings:
    """現在の APP_ENV に対応する設定を読み込む。

    呼ぶたびに環境変数と .env を読み込み直す。アプリからはモジュール変数 settings を使う。

    Returns:
        BaseAppSettings: 実行環境に応じた設定オブジェクト。

    Raises:
        ValidationError: 必須の環境変数（DISCORD__TOKEN）がない、または値が不正なとき。
    """
    env = _AppEnvSettings().app_env
    return _SETTINGS_BY_ENV[env]()


settings = load_settings()
