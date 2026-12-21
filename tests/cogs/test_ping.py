from unittest.mock import AsyncMock, MagicMock

from cogs.ping import Ping


async def test_ping_responds_with_latency_in_ms() -> None:
    """latency が ms に換算されて応答されることを確認する。"""
    bot = MagicMock()
    bot.latency = 0.0123
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()

    cog = Ping(bot)
    await cog.ping.callback(cog, interaction)

    interaction.response.send_message.assert_awaited_once_with("Pong! 12ms")
