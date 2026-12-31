import logging

import pytest

from core.webhook_handler import DiscordWebhookHandler, build_content
from tests.core.conftest import WebhookServer


def _make_record(message: str) -> logging.LogRecord:
    """送信するログのレコードを作る。

    Args:
        message (str): ログのメッセージ。

    Returns:
        logging.LogRecord: ERROR のレコード。
    """
    return logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=None,
        exc_info=None,
    )


def test_sends_request_accepted_by_discord(webhook_server: WebhookServer) -> None:
    """Discord に拒否されず、メンションの通知も飛ばさない形で送ることを確認する。

    Python 標準の User-Agent で送ると、Discord は 403 で拒否する。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
    """
    handler = DiscordWebhookHandler(webhook_server.webhook_url)

    handler.handle(_make_record("@everyone failed"))

    request = webhook_server.received.get(timeout=5)
    assert request.user_agent == "DiscordBot (error log webhook, 1.0)"
    assert request.content_type == "application/json"
    assert request.body == {
        "content": "```\n@everyone failed\n```",
        "allowed_mentions": {"parse": []},
    }


def test_failed_request_is_logged_as_warning(
    webhook_server: WebhookServer, caplog: pytest.LogCaptureFixture
) -> None:
    """送信に失敗しても例外を出さず、URL を含まない WARNING を残して、次のログも送ることを確認する。

    ERROR で残すと、その送信がまた失敗して無限に繰り返す。

    Args:
        webhook_server (WebhookServer): リクエストを受け取るローカルサーバー。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    webhook_server.response_status = 404
    handler = DiscordWebhookHandler(webhook_server.webhook_url)

    handler.handle(_make_record("first"))
    handler.handle(_make_record("second"))

    assert "first" in webhook_server.received.get(timeout=5).body["content"]
    assert "second" in webhook_server.received.get(timeout=5).body["content"]
    assert [record.levelno for record in caplog.records] == [logging.WARNING] * 2
    assert "HTTP Error 404" in caplog.text
    assert "secret-token" not in caplog.text


def test_long_content_keeps_head_and_tail() -> None:
    """Discord の上限を超えるログが2000文字以下になり、先頭と末尾が残ることを確認する。

    先頭には何が起きたか、末尾には例外の種類とメッセージがある。
    """
    content = build_content("failed to start\n" + "x" * 3000 + "\nValueError: boom")

    assert len(content) <= 2000
    assert content.startswith("```\nfailed to start\n")
    assert "...(省略)..." in content
    assert content.endswith("\nValueError: boom\n```")


def test_content_at_limit_is_not_shortened() -> None:
    """コードブロック込みでちょうど2000文字になるログは、省略されないことを確認する。"""
    text = "x" * (2000 - len("```\n\n```"))

    assert build_content(text) == f"```\n{text}\n```"


def test_code_fence_in_log_does_not_break_code_block() -> None:
    """ログに ``` が含まれていても、コードブロックが途中で閉じないことを確認する。"""
    assert build_content("a ```py\nb``` c") == "```\na '''py\nb''' c\n```"
