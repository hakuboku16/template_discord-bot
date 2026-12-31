import logging
import math
import pkgutil

import discord
from discord import app_commands
from discord.ext import commands

import cogs

logger = logging.getLogger(__name__)

ERROR_MESSAGE = "エラーが発生しました。時間をおいて再度お試しください。"
CHECK_FAILURE_MESSAGE = "このコマンドを実行する条件を満たしていません。"
MISSING_PERMISSION_MESSAGE = "このコマンドを実行する権限がありません。"
BOT_MISSING_PERMISSION_MESSAGE = (
    "bot に必要な権限がありません。サーバーの管理者にお問い合わせください。"
)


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


def error_message_for(error: app_commands.AppCommandError) -> str:
    """コマンドが失敗したとき、実行したユーザーに返すメッセージを例外の種類から決める。

    Args:
        error (app_commands.AppCommandError): コマンドで発生した例外。

    Returns:
        str: ユーザーに返すメッセージ。
    """
    # 以下の例外はどれも CheckFailure のサブクラスのため、CheckFailure より先に判定する
    if isinstance(error, app_commands.CommandOnCooldown):
        return f"クールダウン中です。{math.ceil(error.retry_after)}秒後に再度お試しください。"
    if isinstance(error, app_commands.BotMissingPermissions):
        return BOT_MISSING_PERMISSION_MESSAGE
    if isinstance(
        error,
        (
            app_commands.MissingPermissions,
            app_commands.MissingRole,
            app_commands.MissingAnyRole,
        ),
    ):
        return MISSING_PERMISSION_MESSAGE
    if isinstance(error, app_commands.CheckFailure):
        return CHECK_FAILURE_MESSAGE
    return ERROR_MESSAGE


async def _delete_thinking_message(interaction: discord.Interaction) -> None:
    """defer で出した「考え中」の表示が残っていれば消す。

    Args:
        interaction (discord.Interaction): 応答済みのインタラクション。

    Raises:
        discord.HTTPException: 表示の取得や削除に失敗したとき。すでに消えていたときは含まない。
    """
    if (
        interaction.response.type
        is not discord.InteractionResponseType.deferred_channel_message
    ):
        return
    try:
        original = await interaction.original_response()
        # response.type は結果を送った後も defer のままのため、確かめずに消すと、届いた結果まで消える
        if original.flags.loading:
            await interaction.delete_original_response()
    except discord.NotFound:
        # コマンドが自分で消していることがある。その場合も、失敗を知らせるメッセージは送る
        pass


class BotCommandTree(app_commands.CommandTree):
    """コマンドが失敗したことを、実行したユーザーに知らせる CommandTree。"""

    async def on_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        """エラーをログに出し、実行したユーザーにだけ見えるメッセージで失敗を伝える。

        権限チェックやクールダウンで止められたときは、ログに出さずに理由だけを伝える。
        コマンドや Cog に個別のエラー処理があるときは、そちらに任せて何もしない。

        Args:
            interaction (discord.Interaction): 失敗したコマンドのインタラクション。
            error (app_commands.AppCommandError): コマンドで発生した例外。
        """
        command = interaction.command
        # 個別のエラー処理がユーザーに応答するため、ここでも送ると2通届く
        if command is not None and command._has_any_error_handlers():
            return
        # チェックで止められたのは利用者の操作によるもので、bot の不具合ではないため記録しない
        if not isinstance(error, app_commands.CheckFailure):
            await super().on_error(interaction, error)
        message = error_message_for(error)
        try:
            if interaction.response.is_done():
                # 「考え中」の表示が残っていると、followup はその書き換えになり、ephemeral が無視される
                await _delete_thinking_message(interaction)
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            # 応答期限切れなどで送れないことがある。元のエラーは記録済みか記録不要のため、ここで止める
            logger.warning("failed to send error message", exc_info=True)


class InitialConnectionError(Exception):
    """ログイン後、Discord への最初の接続に失敗したことを表す例外。"""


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
            tree_cls=BotCommandTree,
        )
        self.dev_guild_id = dev_guild_id
        # 起動の失敗と稼働中の異常終了を main が区別するために使う
        # discord.py の is_ready() は終了処理で False に戻るため、bot.run() が終わった後の判定には使えない
        self.has_started = False

    async def setup_hook(self) -> None:
        """ログイン後、接続前に cogs を読み込み、コマンドを同期する。

        Raises:
            commands.ExtensionError: 拡張の読み込みに失敗したとき。
            discord.HTTPException: コマンドの同期に失敗したとき。
        """
        for extension in find_extensions():
            await self.load_extension(extension)
        await self._sync_commands()

    async def connect(self, *, reconnect: bool = True) -> None:
        """Discord に接続し、切断されるまでイベントを受け取り続ける。

        Args:
            reconnect (bool): 通信が切れたときに再接続するかどうか。

        Raises:
            InitialConnectionError: 最初の接続に失敗したとき。元の例外は __cause__ に入る。
        """
        try:
            await super().connect(reconnect=reconnect)
        except AttributeError as error:
            # discord.py は再接続の準備で、最初の接続に成功するまで None の self.ws を読む
            # 元の通信エラーが AttributeError に変わり、main がコードの不具合と区別できないため、ここで変換する
            if self.ws is None and error.__context__ is not None:
                raise InitialConnectionError(
                    "could not establish the initial connection to discord"
                ) from error.__context__
            raise

    async def on_ready(self) -> None:
        """接続が完了したことを記録する。

        再接続のたびに呼ばれることがある。Cog に on_ready のリスナーを書いた場合、そちらも通常どおり呼ばれる。
        """
        self.has_started = True

    async def on_message(self, message: discord.Message) -> None:
        """メッセージをテキストコマンドとして処理しない。

        既定のままだと、bot へのメンションに英語のヘルプを返したり、ERROR ログを出したりする。
        Cog に on_message のリスナーを書いた場合、そちらは通常どおり呼ばれる。

        Args:
            message (discord.Message): 受信したメッセージ。
        """

    async def _sync_commands(self) -> None:
        """スラッシュコマンドを Discord に同期する。

        Raises:
            discord.HTTPException: 同期に失敗したとき。
        """
        if self.dev_guild_id is None:
            synced = await self.tree.sync()
            destination = "all guilds"
        else:
            guild = discord.Object(id=self.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            destination = f"guild {self.dev_guild_id}"
        logger.info("synced %d command(s) to %s", len(synced), destination)
