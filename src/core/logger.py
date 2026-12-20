import logging
from logging.handlers import TimedRotatingFileHandler

from core.config import settings


def setup_logger() -> None:
    """ロガーを設定する。

    アプリケーションの起動時に1回呼び出す。
    他のモジュールで同じロガーを使う場合は logging.getLogger(__name__) で取得する。
    """

    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    # 既に何らかのハンドラが設定されている場合は重複を避けるためにスキップ
    if logger.handlers:
        return

    formatter = logging.Formatter(settings.log.format)

    # 1. コンソールハンドラの設定
    console_handler = logging.StreamHandler()
    console_handler.setLevel(_get_level(settings.log.console_level))
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)

    # ファイルを出力しない場合はここで終了
    log_dir_path = settings.log.dir_path
    if log_dir_path is None:
        return

    # 2. ファイルハンドラの設定 (日付ローテーション対応)
    log_dir_path.mkdir(parents=True, exist_ok=True)
    log_file_path = log_dir_path / settings.log.file_path

    file_handler = TimedRotatingFileHandler(
        filename=log_file_path,
        when="midnight",
        interval=1,
        backupCount=settings.log.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(_get_level(settings.log.file_level))
    file_handler.setFormatter(formatter)
    file_handler.suffix = "%Y-%m-%d"

    logger.addHandler(file_handler)


def _get_level(level: str | int) -> int:
    """文字列または整数のログレベルを logging モジュールの定数（int）に変換する

    Args:
        level (str | int): 変換対象のログレベル

    Returns:
        int: loggingモジュールで定義されたログレベル（整数値）。
    """
    if isinstance(level, str):
        # "DEBUG" などの文字列を logging.DEBUG(10) に変換
        return getattr(logging, level.upper())

    return level
