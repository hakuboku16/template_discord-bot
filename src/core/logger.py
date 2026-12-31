import atexit
import logging
import queue
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler

from pydantic import SecretStr

from core.config import LogConfig
from core.webhook_handler import DiscordWebhookHandler, is_not_temporary_disconnect

_configured: bool = False


def _add_webhook_handler(
    logger: logging.Logger, url: SecretStr, formatter: logging.Formatter
) -> None:
    """ERROR 以上のログを Discord の Webhook に送るハンドラを付ける。

    Args:
        logger (logging.Logger): ハンドラを付けるロガー。
        url (SecretStr): 送信先の Webhook の URL。
        formatter (logging.Formatter): ログの書式。
    """
    # ログはイベントループの中で出力されるため、直接送ると、送信が終わるまで bot 全体が止まる
    log_queue: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    queue_handler = QueueHandler(log_queue)
    queue_handler.setLevel(logging.ERROR)
    queue_handler.setFormatter(formatter)
    queue_handler.addFilter(is_not_temporary_disconnect)

    # QueueHandler がトレースバックまで整形して渡すため、ここにも formatter を付けると書式が二重になる
    webhook_handler = DiscordWebhookHandler(url.get_secret_value())
    listener = QueueListener(log_queue, webhook_handler)
    listener.start()
    # 送信用のスレッドはプロセスの終了を待たせないため、待たないと起動失敗のログが送られる前に終わる
    atexit.register(listener.stop)

    logger.addHandler(queue_handler)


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

    # ログフォルダを作れずに起動に失敗したときも通知するため、フォルダの作成より前に付ける
    if log_config.error_webhook_url is not None:
        _add_webhook_handler(logger, log_config.error_webhook_url, formatter)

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
