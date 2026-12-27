import discord
from discord import app_commands
from discord.ext import commands


class Ping(commands.Cog):
    """/ping コマンドを提供する Cog。"""

    def __init__(self, bot: commands.Bot) -> None:
        """Cog を初期化する。

        Args:
            bot (commands.Bot): この Cog を登録する bot。
        """
        self.bot = bot

    @app_commands.command(name="ping", description="bot の応答速度を返します")
    async def ping(self, interaction: discord.Interaction) -> None:
        """WebSocket の遅延をミリ秒で返信する。

        Args:
            interaction (discord.Interaction): コマンド実行時のインタラクション。
        """
        await interaction.response.send_message(
            f"Pong! {round(self.bot.latency * 1000)}ms"
        )


async def setup(bot: commands.Bot) -> None:
    """拡張の読み込み時に Cog を登録する。

    Args:
        bot (commands.Bot): Cog を登録する bot。
    """
    await bot.add_cog(Ping(bot))
