import json
import logging
import urllib.request

logger = logging.getLogger(__name__)

# Discord の1メッセージの上限
MAX_CONTENT_LENGTH = 2000
OMISSION = "\n...(省略)...\n"


def build_content(log_text: str) -> str:
    """ログを、Discord に送るメッセージの本文にする。

    長いログは、何が起きたかが分かる先頭と、例外の種類とメッセージがある末尾を残し、中間を省略する。

    Args:
        log_text (str): 整形済みのログ。

    Returns:
        str: コードブロックで囲んだ、2000文字以下の本文。
    """
    # そのまま送ると、コードブロックが途中で閉じる
    text = log_text.replace("```", "'''")
    max_text_length = MAX_CONTENT_LENGTH - len("```\n\n```")
    if len(text) > max_text_length:
        kept_length = (max_text_length - len(OMISSION)) // 2
        text = f"{text[:kept_length]}{OMISSION}{text[-kept_length:]}"
    return f"```\n{text}\n```"


def is_not_temporary_disconnect(record: logging.LogRecord) -> bool:
    """discord.py が自動で再接続する切断のログ以外かどうかを判定する。

    discord.py は、放っておいても直る切断も ERROR で出す。

    Args:
        record (logging.LogRecord): 判定するログ。

    Returns:
        bool: 一時的な切断のログなら False、それ以外は True。
    """
    return not (
        record.name == "discord.client"
        and record.getMessage().startswith("Attempting a reconnect in ")
    )


class DiscordWebhookHandler(logging.Handler):
    """ログを Discord の Webhook に送るハンドラ。

    送信が終わるまで呼び出し元を待たせるため、イベントループとは別のスレッドで動かす。
    """

    def __init__(self, url: str) -> None:
        """ハンドラを初期化する。

        Args:
            url (str): 送信先の Webhook の URL。
        """
        super().__init__()
        self._url = url

    def emit(self, record: logging.LogRecord) -> None:
        """ログを Webhook に送る。

        送信に失敗しても例外は出さず、WARNING のログだけを残す。

        Args:
            record (logging.LogRecord): 送信するログ。
        """
        payload = {
            "content": build_content(self.format(record)),
            # エラー文に @everyone などが含まれていても、通知を飛ばさない
            "allowed_mentions": {"parse": []},
        }
        try:
            request = urllib.request.Request(
                self._url,
                data=json.dumps(payload).encode(),
                headers={
                    "Content-Type": "application/json",
                    # Python 標準の User-Agent だと、Discord が 403(error code: 1010)で拒否する
                    "User-Agent": "DiscordBot (error log webhook, 1.0)",
                },
            )
            with urllib.request.urlopen(request, timeout=10):
                pass
        except Exception:
            # 例外が外に出ると送信用のスレッドが止まり、以後の通知がすべて止まる
            # ERROR で出すと、その送信がまた失敗して無限に繰り返す
            logger.warning("failed to send error log to discord", exc_info=True)
