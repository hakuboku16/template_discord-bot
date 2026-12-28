import logging
from collections.abc import Callable, Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pytest

from core import logger as logger_module
from core.config import LogConfig, settings
from core.logger import setup_logger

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
        setup_logger(log_config)
        new_handlers = [handler for handler in root.handlers if handler not in before]
        added.extend(new_handlers)
        return new_handlers

    yield run

    for handler in added:
        root.removeHandler(handler)
        # Windows では開いたままのログファイルを一時ディレクトリごと消せない
        handler.close()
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
