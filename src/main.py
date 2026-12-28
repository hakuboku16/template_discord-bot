import logging

from bot import Bot
from core.config import settings
from core.logger import setup_logger


def main() -> None:
    """アプリケーションのエントリーポイント。

    ロガーをセットアップし、Discord bot を起動する。

    Raises:
        discord.LoginFailure: トークンが不正なとき。
    """
    setup_logger(settings.log)
    logger = logging.getLogger(__name__)
    logger.info("application started (app_env=%s)", settings.app_env.value)

    bot = Bot(dev_guild_id=settings.discord.dev_guild_id)
    try:
        # discord.py の既定ハンドラを無効にしないと、自前のハンドラと合わせてログが2回出る
        bot.run(settings.discord.token.get_secret_value(), log_handler=None)
    except Exception:
        # ここで記録しないと標準エラー出力にしか出ず、ログファイルから原因を追えない
        logger.critical("bot stopped by an unhandled error", exc_info=True)
        raise


if __name__ == "__main__":
    main()
