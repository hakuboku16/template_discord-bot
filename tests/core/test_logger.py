import logging
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from pydantic import SecretStr

from core import logger as logger_module
from core.config import LogConfig, settings
from core.logger import setup_logger
from tests.core.conftest import WebhookServer

RunSetupLogger = Callable[[LogConfig], list[logging.Handler]]


@pytest.fixture
def run_setup_logger(monkeypatch: pytest.MonkeyPatch) -> Iterator[RunSetupLogger]:
    """setup_logger を呼び、root ロガーに新しく付いたハンドラを返す関数を渡す。

    root ロガーはテスト間で共有されるため、テスト後に付いたハンドラを外してレベルを戻す。
    pytest 自身も root にハンドラを付けるので、それには触れない。

    Args:
        monkeypatch (pytest.MonkeyPatch): 設定済みフラグを戻すための pytest フィクスチャ。

    Returns:
        Iterator[RunSetupLogger]: LogConfig を受け取り、追加されたハンドラを返す関数。
    """
    monkeypatch.setattr(logger_module, "_configured", False)
    exit_callbacks: list[Callable[[], None]] = []
    # 本物の atexit に登録すると、送信用のスレッドがテストの終了まで残り続ける
    monkeypatch.setattr(
        logger_module, "atexit", SimpleNamespace(register=exit_callbacks.append)
    )
    root = logging.getLogger()
    discord_logger = logging.getLogger("discord")
    root_level = root.level
    discord_level = discord_logger.level
    added: list[logging.Handler] = []

    def run(log_config: LogConfig) -> list[logging.Handler]:
        """setup_logger を呼び、呼ぶ前になかったハンドラを返す。

        Args:
            log_config (LogConfig): setup_logger に渡すログ設定。

        Returns:
            list[logging.Handler]: 今回の呼び出しで root に追加されたハンドラ。
        """
        before = list(root.handlers)
        try:
            setup_logger(log_config)
        finally:
            # 途中で例外が出ても、それまでに付いたハンドラを後片付けの対象にする
            new_handlers = [h for h in root.handlers if h not in before]
            added.extend(new_handlers)
        return new_handlers

    yield run

    for handler in added:
        root.removeHandler(handler)
        # Windows では開いたままのログファイルを一時ディレクトリごと消せない
        handler.close()
    for callback in exit_callbacks:
        callback()
    root.setLevel(root_level)
    discord_logger.setLevel(discord_level)


def test_adds_console_and_file_handlers(
    run_setup_logger: RunSetupLogger, tmp_path: Path
) -> None:
    """root に別のハンドラがあっても、コンソールとファイルのハンドラが設定どおりに付くことを確認する。

    pytest の実行中は、pytest 自身が root にハンドラを付けている。

    Args:
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
        tmp_path (Path): ログの出力先にする一時ディレクトリ。
    """
    assert logging.getLogger().handlers

    handlers = run_setup_logger(
        # LogConfig(...) を直接作ると、LogConfig に必須項目を追加したときに失敗する
        settings.log.model_copy(
            update={
                "console_level": "INFO",
                "file_level": "WARNING",
                "dir_path": tmp_path,
            }
        )
    )

    file_handlers = [h for h in handlers if isinstance(h, RotatingFileHandler)]
    console_handlers = [h for h in handlers if h not in file_handlers]
    assert len(file_handlers) == 1
    assert len(console_handlers) == 1
    assert file_handlers[0].level == logging.WARNING
    assert Path(file_handlers[0].baseFilename) == tmp_path / "test.log"
    assert console_handlers[0].level == logging.INFO


def test_skips_file_handler_without_dir_path(run_setup_logger: RunSetupLogger) -> None:
    """dir_path が None のとき、コンソールのハンドラだけが付くことを確認する。

    Args:
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
    """
    handlers = run_setup_logger(settings.log.model_copy(update={"dir_path": None}))

    assert len(handlers) == 1
    assert not isinstance(handlers[0], RotatingFileHandler)


def test_log_files_do_not_grow_without_limit(
    run_setup_logger: RunSetupLogger, tmp_path: Path
) -> None:
    """max_bytes を超えるとファイルが切り替わり、古い世代が backup_count 個までしか残らないことを確認する。

    Args:
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
        tmp_path (Path): ログの出力先にする一時ディレクトリ。
    """
    run_setup_logger(
        settings.log.model_copy(
            update={"dir_path": tmp_path, "max_bytes": 200, "backup_count": 2}
        )
    )

    for _ in range(50):
        logging.getLogger(__name__).error("repeated error")

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        "test.log",
        "test.log.1",
        "test.log.2",
    ]


def test_second_call_adds_no_handlers(run_setup_logger: RunSetupLogger) -> None:
    """2回呼んでも、2回目はハンドラが増えないことを確認する。

    Args:
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
    """
    log_config = settings.log.model_copy(update={"dir_path": None})
    run_setup_logger(log_config)

    assert run_setup_logger(log_config) == []


def _webhook_config(server: WebhookServer, dir_path: Path | None = None) -> LogConfig:
    """ローカルサーバーを Webhook の送信先にしたログ設定を作る。

    Args:
        server (WebhookServer): 送信先のローカルサーバー。
        dir_path (Path | None): ログの出力先。None ならファイルに出力しない。

    Returns:
        LogConfig: setup_logger に渡すログ設定。
    """
    return settings.log.model_copy(
        update={
            "dir_path": dir_path,
            "error_webhook_url": SecretStr(server.webhook_url),
        }
    )


def test_error_is_sent_to_webhook_without_log_file(
    webhook_server: WebhookServer, run_setup_logger: RunSetupLogger
) -> None:
    """ファイルに出力しない設定でも、ERROR のログがトレースバック付きで Webhook に届くことを確認する。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
    """
    run_setup_logger(_webhook_config(webhook_server))

    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger(__name__).exception("command failed")

    content = webhook_server.received.get(timeout=5).body["content"]
    assert content.count("ERROR: [test_logger.py-") == 1
    assert content.count("command failed") == 1
    assert content.count("Traceback (most recent call last)") == 1
    assert content.endswith("ValueError: boom\n```")


def test_warning_is_not_sent_to_webhook(
    webhook_server: WebhookServer, run_setup_logger: RunSetupLogger
) -> None:
    """WARNING のログは Webhook に送られないことを確認する。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
    """
    run_setup_logger(_webhook_config(webhook_server))

    logging.getLogger(__name__).warning("only a warning")
    logging.getLogger(__name__).error("real error")

    first = webhook_server.received.get(timeout=5)
    assert "real error" in first.body["content"]


def test_log_dir_creation_failure_is_sent_to_webhook(
    webhook_server: WebhookServer, run_setup_logger: RunSetupLogger, tmp_path: Path
) -> None:
    """ログフォルダを作れずに起動に失敗したときも、その後のログが Webhook に届くことを確認する。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
        tmp_path (Path): フォルダを作れない状態を再現する一時ディレクトリ。
    """
    blocked = tmp_path / "logs"
    blocked.write_text("", encoding="utf-8")

    with pytest.raises(OSError):
        run_setup_logger(_webhook_config(webhook_server, dir_path=blocked))
    logging.getLogger(__name__).critical("failed to start")

    request = webhook_server.received.get(timeout=5)
    assert "failed to start" in request.body["content"]


def test_logging_does_not_wait_for_webhook_response(
    webhook_server: WebhookServer, run_setup_logger: RunSetupLogger
) -> None:
    """Webhook の応答が遅くても、ログの呼び出しがすぐ戻ることを確認する。

    ログはイベントループの中で出力されるため、応答を待つと bot 全体が止まる。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
    """
    run_setup_logger(_webhook_config(webhook_server))
    webhook_server.can_respond.clear()

    logging.getLogger(__name__).error("slow error")

    # 応答を待つ実装では、サーバーが受信を記録するまで呼び出しが戻らない
    assert webhook_server.received.empty()
    webhook_server.can_respond.set()
    request = webhook_server.received.get(timeout=5)
    assert "slow error" in request.body["content"]


async def test_temporary_disconnect_is_not_sent_to_webhook(
    webhook_server: WebhookServer,
    run_setup_logger: RunSetupLogger,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """自動で再接続する切断のログだけが、Webhook に送られないことを確認する。

    discord.py の文言が変わったことに気づけるよう、実際の connect() にログを出させる。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        run_setup_logger (RunSetupLogger): setup_logger を呼び、追加されたハンドラを返す関数。
        monkeypatch (pytest.MonkeyPatch): 接続と再接続の待ち時間を差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    run_setup_logger(_webhook_config(webhook_server))
    disconnected = MagicMock(poll_event=AsyncMock(side_effect=OSError("lost")))
    # 再接続の処理は終わらないため、2回目の接続で例外を出して抜ける
    monkeypatch.setattr(
        "discord.client.DiscordWebSocket.from_client",
        AsyncMock(side_effect=[disconnected, RuntimeError("stop")]),
    )
    monkeypatch.setattr("discord.client.ExponentialBackoff.delay", lambda self: 0)

    with pytest.raises(RuntimeError, match="stop"):
        await discord.Client(intents=discord.Intents.none()).connect()
    logging.getLogger("discord.client").error("other error")

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert [r.name for r in errors] == ["discord.client"] * 2
    first = webhook_server.received.get(timeout=5)
    assert "other error" in first.body["content"]


def test_error_just_before_exit_is_sent_to_webhook(
    webhook_server: WebhookServer, tmp_path: Path
) -> None:
    """ログを出した直後にプロセスが終わっても、Webhook に届くことを確認する。

    起動に失敗したときは、この形で終わる。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        tmp_path (Path): .env のない場所として使う一時ディレクトリ。
    """
    script = """
import logging
import sys

from pydantic import SecretStr

from core.config import settings
from core.logger import setup_logger

url = SecretStr(sys.argv[1])
setup_logger(
    settings.log.model_copy(update={"dir_path": None, "error_webhook_url": url})
)
logging.getLogger("main").critical("failed to start")
"""
    src_path = Path(logger_module.__file__).resolve().parents[1]

    subprocess.run(
        [sys.executable, "-c", script, webhook_server.webhook_url],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(src_path)},
        timeout=60,
        check=True,
    )

    request = webhook_server.received.get(timeout=5)
    assert "failed to start" in request.body["content"]
