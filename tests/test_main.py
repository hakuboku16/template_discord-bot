import logging
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import main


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
