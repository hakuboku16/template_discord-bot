import logging
import os
import runpy
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest
from discord.ext import commands
from discord.gateway import ReconnectWebSocket

import cogs
import main
from bot import Bot
from core.config import AppEnv, settings
from tests.conftest import SETTINGS_ENV_GROUPS


@pytest.fixture(autouse=True)
def _disable_setup_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    """main() が呼ぶ setup_logger を、何もしないモックに差し替える。

    実際に呼ぶと、リポジトリの logs/ に書き込むハンドラが root ロガーに残る。

    Args:
        monkeypatch (pytest.MonkeyPatch): setup_logger を差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setattr("core.logger.setup_logger", MagicMock())


def test_logs_app_env_on_start(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """起動時のログに、読み込まれた環境名が出ることを確認する。

    APP_ENV を空欄にすると開発環境の設定で動くため、ログに出ないと気づけない。

    Args:
        monkeypatch (pytest.MonkeyPatch): 設定と Bot を差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    production = settings.model_copy(update={"app_env": AppEnv.PRODUCTION})
    monkeypatch.setattr("core.config.settings", production)
    monkeypatch.setattr("bot.Bot", MagicMock())
    caplog.set_level(logging.INFO)

    main.main()

    started = [m for m in caplog.messages if "application started" in m]
    assert len(started) == 1
    assert "production" in started[0]


def test_invalid_settings_stop_without_restart(tmp_path: Path) -> None:
    """トークンが未設定のとき、原因を標準エラー出力に残し、再起動されない終了コードで止まることを確認する。

    設定は import 時に読み込まれ、このプロセスでは読み込み済みのため、別のプロセスで起動する。
    トークンがないため、Discord には接続しない。

    Args:
        tmp_path (Path): .env のない場所として使う一時ディレクトリ。
    """
    excluded = (*SETTINGS_ENV_GROUPS, "APP_ENV")
    env = {
        name: value
        for name, value in os.environ.items()
        if name.upper().split("__")[0] not in excluded
    }

    result = subprocess.run(
        [sys.executable, str(Path(main.__file__).resolve())],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert "ValidationError" in result.stderr
    assert "token" in result.stderr
    assert result.returncode == 0


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientConnectionError("Cannot connect to host"),
        TimeoutError(),
        discord.DiscordServerError(
            MagicMock(status=503, reason="Service Unavailable"), "unavailable"
        ),
        discord.HTTPException(
            MagicMock(status=429, reason="Too Many Requests"), "rate limited"
        ),
    ],
    ids=["network", "timeout", "discord_server_error", "rate_limited"],
)
def test_temporary_login_error_requests_restart(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """ログインが一時的な理由で失敗したとき、例外がログに残り、再起動される終了コードが返ることを確認する。

    止めてしまうと、停電などの後にネットワークより先に起動しただけで、手動で起動するまで復帰しない。

    Args:
        error (Exception): ログインで発生する例外。
        monkeypatch (pytest.MonkeyPatch): ログインを失敗させるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    monkeypatch.setattr(discord.Client, "login", AsyncMock(side_effect=error))

    exit_code = main.main()

    assert exit_code == main.EXIT_RESTART
    logged = [record.exc_info[1] for record in caplog.records if record.exc_info]
    assert logged == [error]
    assert caplog.records[-1].levelno == logging.CRITICAL


@pytest.mark.parametrize(
    "error",
    [
        OSError("Network is unreachable"),
        ConnectionResetError(10054, "Connection reset by peer"),
        aiohttp.ClientConnectionError("Cannot connect to host"),
        TimeoutError(),
        ReconnectWebSocket(None),
    ],
    ids=["os_error", "connection_reset", "network", "timeout", "reconnect_request"],
)
def test_initial_connection_error_requests_restart(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """ログイン後の最初の接続に失敗したとき、元の例外がログに残り、再起動される終了コードが返ることを確認する。

    discord.py は元の例外を AttributeError に変えるため、実際の connect() に失敗させる。

    Args:
        error (Exception): 最初の接続で発生する例外。
        monkeypatch (pytest.MonkeyPatch): 接続と再接続の待ち時間を差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    monkeypatch.setattr(discord.Client, "login", AsyncMock())
    monkeypatch.setattr(
        "discord.client.DiscordWebSocket.from_client", AsyncMock(side_effect=error)
    )
    monkeypatch.setattr("discord.client.ExponentialBackoff.delay", lambda self: 0)

    exit_code = main.main()

    assert exit_code == main.EXIT_RESTART
    last = caplog.records[-1]
    assert last.levelno == logging.CRITICAL
    assert last.exc_info is not None
    assert last.exc_info[1] is not None
    assert last.exc_info[1].__cause__ is error


def test_attribute_error_after_connecting_is_not_initial_connection_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """最初の接続に成功した後の AttributeError が、最初の接続の失敗として扱われないことを確認する。

    コードの不具合が通信エラーとして記録されると、原因を追えない。

    Args:
        monkeypatch (pytest.MonkeyPatch): 接続を差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    error = AttributeError("boom")
    # 元の例外がないと、接続に成功したかどうかを見ていない実装でも通ってしまう
    error.__context__ = OSError("lost")
    connected = MagicMock(open=False, poll_event=AsyncMock(side_effect=error))
    monkeypatch.setattr(discord.Client, "login", AsyncMock())
    monkeypatch.setattr(
        "discord.client.DiscordWebSocket.from_client", AsyncMock(return_value=connected)
    )

    exit_code = main.main()

    assert exit_code == main.EXIT_STOP
    logged = [record.exc_info[1] for record in caplog.records if record.exc_info]
    assert logged == [error]


@pytest.mark.parametrize(
    "error",
    [
        discord.LoginFailure("Improper token has been passed."),
        discord.PrivilegedIntentsRequired(None),
        discord.Forbidden(MagicMock(status=403, reason="Forbidden"), "Missing Access"),
        PermissionError("Permission denied"),
        AttributeError("'NoneType' object has no attribute 'sequence'"),
    ],
    ids=[
        "invalid_token",
        "privileged_intents",
        "forbidden",
        "permission_error",
        "bug_in_cog",
    ],
)
def test_permanent_startup_error_stops_without_restart(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """再起動しても直らない失敗のとき、原因の例外がログに残り、再起動されない終了コードが返ることを確認する。

    ログに出さないと標準エラー出力にしか残らず、ログファイルから原因を追えない。

    Args:
        error (Exception): 起動中に発生する例外。
        monkeypatch (pytest.MonkeyPatch): 起動を失敗させるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    monkeypatch.setattr(discord.Client, "login", AsyncMock(side_effect=error))

    exit_code = main.main()

    assert exit_code == main.EXIT_STOP
    logged = [record.exc_info[1] for record in caplog.records if record.exc_info]
    assert logged == [error]
    assert caplog.records[-1].levelno == logging.CRITICAL


def _fail_cog_loading(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    """Cog の読み込みが、指定した例外で失敗する状態にする。

    例外を包む処理は discord.py の実物を通すため、一時ディレクトリに置いた Cog を実際に読み込ませる。

    Args:
        monkeypatch (pytest.MonkeyPatch): Cog の場所とログインを差し替えるための pytest フィクスチャ。
        tmp_path (Path): Cog のファイルを置く一時ディレクトリ。
        error (Exception): Cog の読み込み中に発生させる例外。
    """

    async def login(self: Bot, token: str) -> None:
        """Discord と通信せずに setup_hook だけを呼ぶ、Client.login の代役。

        Args:
            self (Bot): 起動する Bot。
            token (str): Discord bot のトークン。

        Raises:
            commands.ExtensionError: 拡張の読み込みに失敗したとき。
        """
        await self.setup_hook()

    (tmp_path / "failing.py").write_text(
        "from discord.ext import commands\n"
        "\n"
        "\n"
        "async def setup(bot: commands.Bot) -> None:\n"
        "    await bot.add_cog(commands.Cog())\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cogs, "__path__", [str(tmp_path)])
    monkeypatch.setattr(commands.Bot, "add_cog", AsyncMock(side_effect=error))
    monkeypatch.setattr(discord.Client, "login", login)


@pytest.mark.parametrize(
    "error",
    [
        aiohttp.ClientConnectionError("Cannot connect to host"),
        TimeoutError(),
        ConnectionRefusedError("Connection refused"),
        socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"),
        discord.DiscordServerError(
            MagicMock(status=503, reason="Service Unavailable"), "unavailable"
        ),
        discord.HTTPException(
            MagicMock(status=429, reason="Too Many Requests"), "rate limited"
        ),
    ],
    ids=[
        "network",
        "timeout",
        "connection_refused",
        "name_resolution",
        "discord_server_error",
        "rate_limited",
    ],
)
def test_temporary_error_in_cog_requests_restart(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Cog の読み込みが一時的な理由で失敗したとき、元の例外がログに残り、再起動される終了コードが返ることを確認する。

    discord.py は元の例外を ExtensionFailed で包むため、包んだ例外だけを見ると、コードの不具合と区別できない。

    Args:
        error (Exception): Cog の読み込み中に発生する例外。
        monkeypatch (pytest.MonkeyPatch): Cog の読み込みを失敗させるための pytest フィクスチャ。
        tmp_path (Path): Cog のファイルを置く一時ディレクトリ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    _fail_cog_loading(monkeypatch, tmp_path, error)

    exit_code = main.main()

    assert exit_code == main.EXIT_RESTART
    last = caplog.records[-1]
    assert last.levelno == logging.CRITICAL
    assert last.exc_info is not None
    assert last.exc_info[1] is not None
    assert last.exc_info[1].__cause__ is error


@pytest.mark.parametrize(
    "error",
    [RuntimeError("boom"), PermissionError("Permission denied")],
    ids=["bug_in_cog", "permission_error"],
)
def test_permanent_error_in_cog_stops_without_restart(
    error: Exception,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Cog の読み込みが再起動しても直らない理由で失敗したとき、元の例外がログに残り、再起動されない終了コードが返ることを確認する。

    PermissionError は OSError のサブクラスのため、通信エラーを OSError でまとめて判定すると、再起動を繰り返してしまう。

    Args:
        error (Exception): Cog の読み込み中に発生する例外。
        monkeypatch (pytest.MonkeyPatch): Cog の読み込みを失敗させるための pytest フィクスチャ。
        tmp_path (Path): Cog のファイルを置く一時ディレクトリ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    _fail_cog_loading(monkeypatch, tmp_path, error)

    exit_code = main.main()

    assert exit_code == main.EXIT_STOP
    last = caplog.records[-1]
    assert last.levelno == logging.CRITICAL
    assert last.exc_info is not None
    assert last.exc_info[1] is not None
    assert last.exc_info[1].__cause__ is error


def test_crash_after_ready_requests_restart(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """接続が完了した後に例外で落ちたとき、例外がログに残り、再起動される終了コードが返ることを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): 稼働中の異常終了を再現するための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    error = RuntimeError("boom")

    def crash_after_ready(
        self: Bot, token: str, *, log_handler: logging.Handler | None
    ) -> None:
        """接続が完了した状態にしてから例外を出す、Bot.run の代役。

        Args:
            self (Bot): 起動する Bot。
            token (str): Discord bot のトークン。
            log_handler (logging.Handler | None): discord.py のログの出力先。

        Raises:
            RuntimeError: 常に発生する。
        """
        self.has_started = True
        raise error

    monkeypatch.setattr(Bot, "run", crash_after_ready)

    exit_code = main.main()

    assert exit_code == main.EXIT_RESTART
    logged = [record.exc_info[1] for record in caplog.records if record.exc_info]
    assert logged == [error]


def test_normal_return_requests_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    """bot.run() が例外なく戻ったとき、プロセスが 0 以外の終了コードで終わることを確認する。

    PC の終了時も SIGINT でこの経路を通るため、0 で終わると PC の再起動後に bot が復帰しない。
    main() の戻り値だけを見ると、sys.exit() に渡し忘れて常に 0 で終わる不具合に気づけない。

    Args:
        monkeypatch (pytest.MonkeyPatch): Bot.run を差し替えるための pytest フィクスチャ。
    """
    monkeypatch.setattr(Bot, "run", MagicMock(return_value=None))

    with pytest.raises(SystemExit) as exc_info:
        runpy.run_path(main.__file__, run_name="__main__")

    assert exc_info.value.code == 1
