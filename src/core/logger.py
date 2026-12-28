import logging
from logging.handlers import RotatingFileHandler

from core.config import LogConfig

_configured: bool = False


def setup_logger(log_config: LogConfig) -> None:
    """ロガーを設定する。

    アプリケーションの起動時に1回呼び出す。
    他のモジュールで同じロガーを使う場合は logging.getLogger(__name__) で取得する。

    Args:
        log_config (LogConfig): 出力先やレベルなどのログ設定。

    Raises:
        OSError: ログディレクトリを作成できないとき。
    """
    global _configured
    # 2回呼ぶとハンドラが重複し、同じログが2回出る
    if _configured:
        return
    _configured = True

    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)
    # ルートが DEBUG のため、抑えないと discord.py の HTTP 通信やハートビートの DEBUG ログでコンソールが埋まる
    logging.getLogger("discord").setLevel(logging.INFO)

    formatter = logging.Formatter(log_config.format)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_config.console_level)
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)

    log_dir_path = log_config.dir_path
    if log_dir_path is None:
        return

    log_dir_path.mkdir(parents=True, exist_ok=True)
    log_file_path = log_dir_path / log_config.file_path

    # 日付で切り替えると、エラーが連続したときに1日のうちに際限なく大きくなる
    file_handler = RotatingFileHandler(
        filename=log_file_path,
        maxBytes=log_config.max_bytes,
        backupCount=log_config.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(log_config.file_level)
    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
