import logging
import sys

import aiohttp
import discord

logger = logging.getLogger(__name__)

# docker-compose.yml の restart: on-failure は、終了コードが 0 以外のときだけ再起動する
# 設定の誤りなど再起動しても直らない失敗で繰り返すと、Discord の接続回数の上限を超えるため、0 で終わらせて止める
EXIT_STOP = 0
EXIT_RESTART = 1


def main() -> int:
    """アプリケーションのエントリーポイント。

    ロガーをセットアップし、Discord bot を起動する。

    Returns:
        int: プロセスの終了コード。再起動しても直らない理由で起動に失敗したときは EXIT_STOP、
            ログイン前や最初の接続での一時的な通信エラー、一時的なアクセス拒否(HTTP 429)など、
            それ以外は EXIT_RESTART。
    """
    try:
        # 設定の誤りは import の時点で例外になるため、ファイルの先頭で import すると捕まえられない
        from bot import Bot, InitialConnectionError
        from core.config import settings
        from core.logger import setup_logger

        setup_logger(settings.log)
        logger.info("application started (app_env=%s)", settings.app_env.value)
        bot = Bot(dev_guild_id=settings.discord.dev_guild_id)
    except Exception:
        logger.critical("failed to start", exc_info=True)
        return EXIT_STOP

    try:
        # discord.py の既定ハンドラを無効にしないと、自前のハンドラと合わせてログが2回出る
        bot.run(settings.discord.token.get_secret_value(), log_handler=None)
    except (
        aiohttp.ClientError,
        TimeoutError,
        discord.DiscordServerError,
        InitialConnectionError,
    ):
        # 時間がたてば直る失敗のため、止めると停電などの後に、手動で起動するまで復帰しない
        # 一度接続した後の通信エラーは discord.py が再接続するため、ここに来るのは最初の接続に成功する前だけで、
        # 再起動を繰り返しても接続回数の上限には数えられない
        logger.critical("could not reach discord before connecting", exc_info=True)
        return EXIT_RESTART
    except Exception as error:
        # ここで記録しないと標準エラー出力にしか出ず、ログファイルから原因を追えない
        logger.critical("bot stopped by an unhandled error", exc_info=True)
        # Discord の手前の Cloudflare が返す 429 は、discord.py が再試行せずに例外にするが、時間がたてば直る
        # 出るのは接続より前のログインとコマンドの同期のときで、再起動を繰り返しても接続回数の上限には数えられない
        if isinstance(error, discord.HTTPException) and error.status == 429:
            return EXIT_RESTART
        return EXIT_RESTART if bot.has_started else EXIT_STOP
    # PC の終了時にも SIGINT でここに来るため、0 を返すと PC の再起動後に復帰しない
    return EXIT_RESTART


if __name__ == "__main__":
    sys.exit(main())
