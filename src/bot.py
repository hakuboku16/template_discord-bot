import logging
import pkgutil

import discord
from discord.ext import commands

import cogs

logger = logging.getLogger(__name__)


def find_extensions() -> list[str]:
    """cogs パッケージ直下の拡張モジュール名を列挙する。

    Returns:
        list[str]: "cogs.<名前>" 形式のモジュール名。"_" で始まるものは含まない。
    """
    return [
        f"cogs.{module.name}"
        for module in pkgutil.iter_modules(cogs.__path__)
        if not module.name.startswith("_")
    ]


class Bot(commands.Bot):
    """スラッシュコマンドを cogs から自動で読み込む Discord bot。"""

    def __init__(self, dev_guild_id: int | None) -> None:
        """Bot を初期化する。

        Args:
            dev_guild_id (int | None): コマンドを即時反映する開発用ギルドの ID。None なら全サーバーに同期する。
        """
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),
        )
        self.dev_guild_id = dev_guild_id

    async def setup_hook(self) -> None:
        """ログイン後、接続前に cogs を読み込み、コマンドを同期する。

        Raises:
            commands.ExtensionError: 拡張の読み込みに失敗したとき。
            discord.HTTPException: コマンドの同期に失敗したとき。
        """
        for extension in find_extensions():
            await self.load_extension(extension)
        await self._sync_commands()

    async def _sync_commands(self) -> None:
        """スラッシュコマンドを Discord に同期する。

        Raises:
            discord.HTTPException: 同期に失敗したとき。
        """
        if self.dev_guild_id is None:
            synced = await self.tree.sync()
        else:
            guild = discord.Object(id=self.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
        logger.info("synced %d command(s)", len(synced))
