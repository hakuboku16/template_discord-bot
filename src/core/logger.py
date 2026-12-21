import logging
from logging.handlers import TimedRotatingFileHandler

from core.config import settings


def setup_logger() -> None:
    """ロガーを設定する。

    アプリケーションの起動時に1回呼び出す。
    他のモジュールで同じロガーを使う場合は logging.getLogger(__name__) で取得する。

    Raises:
        OSError: ログディレクトリを作成できないとき。
    """

    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)
    # ルートが DEBUG のため、抑えないと discord.py の HTTP 通信やハートビートの DEBUG ログでコンソールが埋まる
    logging.getLogger("discord").setLevel(logging.INFO)

    # 既に何らかのハンドラが設定されている場合は重複を避けるためにスキップ
    if logger.handlers:
        return

    formatter = logging.Formatter(settings.log.format)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(settings.log.console_level)
    console_handler.setFormatter(formatter)

    logger.addHandler(console_handler)

    # ファイルを出力しない場合はここで終了
    log_dir_path = settings.log.dir_path
    if log_dir_path is None:
        return

    log_dir_path.mkdir(parents=True, exist_ok=True)
    log_file_path = log_dir_path / settings.log.file_path

    file_handler = TimedRotatingFileHandler(
        filename=log_file_path,
        when="midnight",
        interval=1,
        backupCount=settings.log.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(settings.log.file_level)
    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
