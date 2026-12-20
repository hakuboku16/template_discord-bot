from enum import Enum
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(str, Enum):
    """アプリケーションの実行環境を表す列挙型。"""

    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogConfig(BaseModel):
    """ログ関連の設定グループ。"""

    console_level: str | int = "DEBUG"
    file_level: str | int = "INFO"
    dir_path: Path | None = Path("logs")
    file_path: Path = Path("python.log")
    format: str = (
        "[%(asctime)s] %(levelname)s: [%(filename)s-%(lineno)d] --> %(message)s"
    )
    backup_count: int = 30  # 30日分(約1ヶ月)のログを保持


class BaseAppSettings(BaseSettings):
    """アプリ全体で共有する設定の基底クラス。

    設定項目はカテゴリごとの BaseModel に集約し、ネストして保持する。
    """

    app_env: AppEnv = AppEnv.DEVELOPMENT

    # ログ設定をグループとして保持
    log: LogConfig = LogConfig()
    # 今後DBやAPIなどの設定が増えたら以下のように追加していく
    # db: DatabaseConfig = DatabaseConfig()
    # api: ApiConfig = ApiConfig()

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # 環境変数でネストされた値を上書きするための区切り文字
        # 例: LOG__LEVEL="DEBUG" と環境変数をセットすると log.level が上書きされる
        env_nested_delimiter="__",
    )


class DevSettings(BaseAppSettings):
    """開発環境向けの設定。"""

    pass  # noqa: PIE790


class TestSettings(BaseAppSettings):
    """テスト環境向けの設定。"""

    # クラス名が "Test" で始まるため pytest が誤ってテストクラスとして収集しようとするのを抑止する。
    __test__ = False

    log: LogConfig = LogConfig(file_path=Path("test.log"))


class ProdSettings(BaseAppSettings):
    """本番環境向けの設定。"""

    log: LogConfig = LogConfig(console_level="INFO", file_level="WARNING")


_SETTINGS_BY_ENV: dict[AppEnv, type[BaseAppSettings]] = {
    AppEnv.DEVELOPMENT: DevSettings,
    AppEnv.TEST: TestSettings,
    AppEnv.PRODUCTION: ProdSettings,
}


@lru_cache
def get_settings() -> BaseAppSettings:
    """現在の APP_ENV に対応する設定インスタンスを返す。

    結果は lru_cache によりキャッシュされ、プロセス内で同一インスタンスを返す。

    Returns:
        BaseAppSettings: 実行環境に応じた設定オブジェクト。
    """
    env = BaseAppSettings().app_env
    return _SETTINGS_BY_ENV[env]()


settings = get_settings()
