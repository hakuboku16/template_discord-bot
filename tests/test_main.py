import logging
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import main
from core.config import AppEnv


def test_logs_app_env_on_start(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """起動時のログに、読み込まれた環境名が出ることを確認する。

    APP_ENV を空欄にすると開発環境の設定で動くため、ログに出ないと気づけない。

    Args:
        monkeypatch (pytest.MonkeyPatch): 設定と Bot を差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    production = main.settings.model_copy(update={"app_env": AppEnv.PRODUCTION})
    monkeypatch.setattr(main, "settings", production)
    monkeypatch.setattr(main, "Bot", MagicMock())
    # 実際に呼ぶと、リポジトリの logs/ に書き込むハンドラが root ロガーに残る
    monkeypatch.setattr(main, "setup_logger", MagicMock())
    caplog.set_level(logging.INFO)

    main.main()

    started = [m for m in caplog.messages if "application started" in m]
    assert len(started) == 1
    assert "production" in started[0]


def test_logs_error_that_stops_bot(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """起動に失敗したとき、原因の例外がログに残り、呼び出し元にも伝わることを確認する。

    ログに出さないと標準エラー出力にしか残らず、ログファイルから原因を追えない。

    Args:
        monkeypatch (pytest.MonkeyPatch): ログインを失敗させるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    error = discord.LoginFailure("Improper token has been passed.")
    monkeypatch.setattr(discord.Client, "login", AsyncMock(side_effect=error))
    # 実際に呼ぶと、リポジトリの logs/ に書き込むハンドラが root ロガーに残る
    monkeypatch.setattr(main, "setup_logger", MagicMock())

    with pytest.raises(discord.LoginFailure):
        main.main()

    logged = [record.exc_info[1] for record in caplog.records if record.exc_info]
    assert logged == [error]
    assert caplog.records[-1].levelno == logging.CRITICAL
