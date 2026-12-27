from unittest.mock import AsyncMock, MagicMock

from bot import Bot
from cogs.ping import Ping, setup


async def test_ping_responds_with_latency_in_ms() -> None:
    """latency が ms に換算されて応答されることを確認する。"""
    bot = MagicMock()
    bot.latency = 0.0123
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()

    cog = Ping(bot)
    # callback の型は self ありとなしの形の Union で、self なしの形でも検査されてエラーになる
    await cog.ping.callback(cog, interaction)  # pyright: ignore[reportCallIssue]

    interaction.response.send_message.assert_awaited_once_with("Pong! 12ms")


async def test_setup_registers_ping_command() -> None:
    """拡張として読み込んだとき、/ping が登録されることを確認する。"""
    bot = Bot(dev_guild_id=None)

    await setup(bot)

    assert bot.tree.get_command("ping") is not None
