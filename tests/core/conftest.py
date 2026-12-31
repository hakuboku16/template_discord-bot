import json
import queue
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import TypedDict

import pytest


class WebhookBody(TypedDict):
    """Webhook に送られる JSON の形。"""

    content: str
    allowed_mentions: dict[str, list[str]]


@dataclass
class ReceivedRequest:
    """ローカルサーバーが受け取ったリクエスト。"""

    user_agent: str
    content_type: str
    body: WebhookBody


class WebhookServer(HTTPServer):
    """Discord の代わりに Webhook のリクエストを受け取るローカルサーバー。"""

    def __init__(self) -> None:
        """空いているポートで待ち受ける。"""
        super().__init__(("127.0.0.1", 0), WebhookRequestHandler)
        self.received: queue.Queue[ReceivedRequest] = queue.Queue()
        self.response_status = 204
        # clear() すると、set() するまで応答を遅らせられる
        self.can_respond = threading.Event()
        self.can_respond.set()

    @property
    def webhook_url(self) -> str:
        """送信先として設定する URL。

        Returns:
            str: Discord の Webhook と同じ形のパスを持つ URL。
        """
        return f"http://127.0.0.1:{self.server_port}/api/webhooks/1/secret-token"


class WebhookRequestHandler(BaseHTTPRequestHandler):
    """受け取ったリクエストを WebhookServer.received に入れるハンドラ。"""

    server: WebhookServer

    def do_POST(self) -> None:
        """リクエストを記録し、WebhookServer.response_status で応答する。"""
        body: WebhookBody = json.loads(
            self.rfile.read(int(self.headers["Content-Length"]))
        )
        # 期限を付けないと、応答を待つ実装に戻ったときにテストが失敗せずに止まる
        self.server.can_respond.wait(timeout=5)
        self.server.received.put(
            ReceivedRequest(
                user_agent=self.headers["User-Agent"],
                content_type=self.headers["Content-Type"],
                body=body,
            )
        )
        self.send_response(self.server.response_status)
        self.end_headers()


@pytest.fixture
def webhook_server() -> Iterator[WebhookServer]:
    """Webhook のリクエストを受け取るローカルサーバーを起動する。

    Returns:
        Iterator[WebhookServer]: 起動済みのローカルサーバー。
    """
    server = WebhookServer()
    # 既定の 0.5 秒だと、shutdown() のたびにその分だけテストが遅くなる
    thread = threading.Thread(target=server.serve_forever, args=(0.01,))
    thread.start()

    yield server

    server.shutdown()
    thread.join()
    server.server_close()
