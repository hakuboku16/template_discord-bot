import asyncio
import logging
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, call

import discord
import pytest
from discord import app_commands
from discord.ext import commands

import cogs
from bot import (
    BOT_MISSING_PERMISSION_MESSAGE,
    CHECK_FAILURE_MESSAGE,
    ERROR_MESSAGE,
    MISSING_PERMISSION_MESSAGE,
    Bot,
    error_message_for,
    find_extensions,
)

_SAMPLE_COG = """
import discord
from discord import app_commands
from discord.ext import commands


class Sample(commands.Cog):
    @app_commands.command(name="sample", description="sample")
    async def sample(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message("ok")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Sample())
"""


@pytest.fixture
def cogs_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    """cogs パッケージの探索先を空の一時ディレクトリに差し替える。

    同梱のサンプル(ping)を消してもテストが壊れないよう、cog はテスト自身が置く。

    Args:
        monkeypatch (pytest.MonkeyPatch): cogs.__path__ を差し替えるための pytest フィクスチャ。
        tmp_path (Path): テストごとの一時ディレクトリ。

    Returns:
        Iterator[Path]: cog を置く一時ディレクトリ。
    """
    monkeypatch.setattr(cogs, "__path__", [str(tmp_path)])
    modules_before = set(sys.modules)
    yield tmp_path
    # sys.modules に残ると、同じ名前の cog を別のテストで読み込むときに古いものが使われる
    for name in set(sys.modules) - modules_before:
        if name.startswith("cogs."):
            del sys.modules[name]


def _make_bot_with_mock_tree(
    monkeypatch: pytest.MonkeyPatch, dev_guild_id: int | None
) -> tuple[Bot, MagicMock]:
    """tree をモックに差し替えた Bot を作る。

    Args:
        monkeypatch (pytest.MonkeyPatch): tree プロパティを差し替えるための pytest フィクスチャ。
        dev_guild_id (int | None): Bot に渡す開発用ギルドの ID。

    Returns:
        tuple[Bot, MagicMock]: Bot と、差し替えた tree のモック。
    """
    tree = MagicMock()
    tree.sync = AsyncMock(return_value=[])
    # tree は読み取り専用プロパティのため、クラス側を差し替える
    monkeypatch.setattr(Bot, "tree", property(lambda self: tree))
    return Bot(dev_guild_id=dev_guild_id), tree


def _make_interaction(*, response_done: bool) -> MagicMock:
    """エラー通知の送り先として使う Interaction のモックを作る。

    Args:
        response_done (bool): すでに応答済み(defer や send_message の後)かどうか。

    Returns:
        MagicMock: response と followup の送信をモックにした Interaction。
    """
    interaction = MagicMock()
    interaction.command = None
    interaction.response.is_done.return_value = response_done
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _make_deferred_interaction(*, loading: bool) -> MagicMock:
    """defer した後の Interaction のモックを作る。

    Args:
        loading (bool): 「考え中」の表示が残っているかどうか。結果を送った後なら False。

    Returns:
        MagicMock: 最初の応答の取得と削除もモックにした Interaction。
    """
    interaction = _make_interaction(response_done=True)
    interaction.response.type = discord.InteractionResponseType.deferred_channel_message
    interaction.original_response = AsyncMock(
        return_value=MagicMock(flags=discord.MessageFlags(loading=loading))
    )
    interaction.delete_original_response = AsyncMock()
    return interaction


def test_find_extensions_skips_underscore_modules(cogs_dir: Path) -> None:
    """cogs 配下のモジュールのうち、"_" で始まるもの以外が列挙されることを確認する。

    Args:
        cogs_dir (Path): cog を置く一時ディレクトリ。
    """
    (cogs_dir / "sample.py").write_text(_SAMPLE_COG, encoding="utf-8")
    (cogs_dir / "_helper.py").write_text("", encoding="utf-8")

    assert find_extensions() == ["cogs.sample"]


async def test_sync_commands_to_dev_guild(monkeypatch: pytest.MonkeyPatch) -> None:
    """dev_guild_id があるとき、ギルドへコピーして同期することを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): tree プロパティを差し替えるための pytest フィクスチャ。
    """
    bot, tree = _make_bot_with_mock_tree(monkeypatch, dev_guild_id=123)

    await bot._sync_commands()

    guild = tree.copy_global_to.call_args.kwargs["guild"]
    assert isinstance(guild, discord.Object)
    assert guild.id == 123
    tree.sync.assert_awaited_once_with(guild=guild)


async def test_sync_commands_globally(monkeypatch: pytest.MonkeyPatch) -> None:
    """dev_guild_id がないとき、全サーバーへ同期することを確認する。

    Args:
        monkeypatch (pytest.MonkeyPatch): tree プロパティを差し替えるための pytest フィクスチャ。
    """
    bot, tree = _make_bot_with_mock_tree(monkeypatch, dev_guild_id=None)

    await bot._sync_commands()

    tree.copy_global_to.assert_not_called()
    tree.sync.assert_awaited_once_with()


@pytest.mark.parametrize(
    ("dev_guild_id", "expected"),
    [(123, "guild 123"), (None, "all guilds")],
    ids=["dev_guild", "global"],
)
async def test_sync_commands_logs_destination(
    dev_guild_id: int | None,
    expected: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """同期したときのログに、同期先が出ることを確認する。

    DISCORD__DEV_GUILD_ID を空欄にすると全サーバーに同期されるため、ログに出ないと気づけない。

    Args:
        dev_guild_id (int | None): Bot に渡す開発用ギルドの ID。
        expected (str): ログに出るはずの同期先。
        monkeypatch (pytest.MonkeyPatch): tree プロパティを差し替えるための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    bot, _ = _make_bot_with_mock_tree(monkeypatch, dev_guild_id=dev_guild_id)
    caplog.set_level(logging.INFO)

    await bot._sync_commands()

    synced = [m for m in caplog.messages if "synced" in m]
    assert len(synced) == 1
    assert expected in synced[0]


async def test_setup_hook_registers_and_syncs_commands(cogs_dir: Path) -> None:
    """setup_hook で cogs 配下のコマンドが登録され、同期まで行われることを確認する。

    Args:
        cogs_dir (Path): cog を置く一時ディレクトリ。
    """
    (cogs_dir / "sample.py").write_text(_SAMPLE_COG, encoding="utf-8")
    bot = Bot(dev_guild_id=None)
    bot.tree.sync = AsyncMock(return_value=[])

    await bot.setup_hook()

    assert bot.tree.get_command("sample") is not None
    bot.tree.sync.assert_awaited_once_with()


async def test_has_started_becomes_true_on_ready() -> None:
    """接続が完了するまで has_started が False で、完了すると True になることを確認する。

    main はこの値で、起動の失敗(再起動しない)と稼働中の異常終了(再起動する)を区別する。
    """
    async with Bot(dev_guild_id=None) as bot:
        assert bot.has_started is False

        bot.dispatch("ready")
        # on_ready は別タスクで動くため、そのタスクに実行の順番を回す
        await asyncio.sleep(0)

        assert bot.has_started is True


async def test_on_error_notifies_user_with_ephemeral_message() -> None:
    """未応答のコマンドが失敗したとき、本人にだけ見えるメッセージで知らせることを確認する。"""
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=False)

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.call_args.kwargs["ephemeral"] is True
    interaction.followup.send.assert_not_awaited()


async def test_on_error_uses_followup_after_response() -> None:
    """応答済みのコマンドが失敗したとき、followup で知らせることを確認する。

    応答済みの interaction に send_message すると InteractionResponded になるため。
    """
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=True)

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.followup.send.assert_awaited_once()
    assert interaction.followup.send.call_args.kwargs["ephemeral"] is True
    interaction.response.send_message.assert_not_awaited()


async def test_on_error_deletes_thinking_message_before_followup() -> None:
    """defer したまま失敗したとき、「考え中」の表示を消してから、本人にだけ知らせることを確認する。

    表示が残っていると、followup はその表示の書き換えになり、ephemeral を付けても全員に見える。
    """
    bot = Bot(dev_guild_id=None)
    interaction = _make_deferred_interaction(loading=True)

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.assert_has_calls(
        [
            call.delete_original_response(),
            call.followup.send(ERROR_MESSAGE, ephemeral=True),
        ]
    )
    interaction.delete_original_response.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()


async def test_on_error_keeps_result_sent_after_defer() -> None:
    """defer して結果を送った後に失敗したとき、その結果を消さずに知らせることを確認する。"""
    bot = Bot(dev_guild_id=None)
    interaction = _make_deferred_interaction(loading=False)

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.delete_original_response.assert_not_awaited()
    interaction.followup.send.assert_awaited_once_with(ERROR_MESSAGE, ephemeral=True)


async def test_on_error_notifies_even_if_thinking_message_is_gone() -> None:
    """「考え中」の表示をコマンドが自分で消していても、失敗を知らせることを確認する。"""
    bot = Bot(dev_guild_id=None)
    interaction = _make_deferred_interaction(loading=True)
    interaction.original_response.side_effect = discord.NotFound(
        MagicMock(status=404, reason="Not Found"), "Unknown Message"
    )

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.followup.send.assert_awaited_once_with(ERROR_MESSAGE, ephemeral=True)


async def test_on_error_leaves_reply_to_command_error_handler() -> None:
    """コマンドに個別のエラー処理があるとき、共通のメッセージを重ねて送らないことを確認する。"""

    class HandlesOwnError(commands.Cog):
        """自分でエラーに応答するコマンドを持つ Cog。"""

        @app_commands.command(name="sample", description="sample")
        async def sample(self, interaction: discord.Interaction) -> None:
            """何もしないコマンド。

            Args:
                interaction (discord.Interaction): コマンド実行時のインタラクション。
            """

        @sample.error
        async def sample_error(
            self, interaction: discord.Interaction, error: app_commands.AppCommandError
        ) -> None:
            """sample コマンド専用のエラー処理。

            Args:
                interaction (discord.Interaction): 失敗したコマンドのインタラクション。
                error (app_commands.AppCommandError): コマンドで発生した例外。
            """

    bot = Bot(dev_guild_id=None)
    await bot.add_cog(HandlesOwnError())
    interaction = _make_interaction(response_done=True)
    interaction.command = bot.tree.get_command("sample")

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))

    interaction.followup.send.assert_not_awaited()
    interaction.response.send_message.assert_not_awaited()


async def test_on_error_ignores_failure_to_notify() -> None:
    """応答期限切れなどで通知を送れなくても、例外を外に出さないことを確認する。"""
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=False)
    interaction.response.send_message.side_effect = discord.NotFound(
        MagicMock(status=404, reason="Not Found"), "Unknown interaction"
    )

    await bot.tree.on_error(interaction, app_commands.AppCommandError("boom"))


async def test_on_error_logs_unexpected_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """チェック以外の例外で失敗したとき、原因の例外が ERROR ログに1件だけ残ることを確認する。

    ログに出ないと、ユーザーに失敗を知らせるだけで、原因を追えない。

    Args:
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=False)
    error = app_commands.AppCommandError("boom")

    await bot.tree.on_error(interaction, error)

    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert [record.exc_info[1] for record in errors if record.exc_info] == [error]
    assert len(errors) == 1


async def test_on_error_tells_cooldown_seconds_without_error_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """クールダウン中のとき、残り秒数を本人にだけ知らせ、ERROR ログを出さないことを確認する。

    Args:
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=False)
    error = app_commands.CommandOnCooldown(
        app_commands.Cooldown(1, 10), retry_after=2.3
    )

    await bot.tree.on_error(interaction, error)

    send_message = interaction.response.send_message
    assert "3秒後" in send_message.call_args.args[0]
    assert send_message.call_args.kwargs["ephemeral"] is True
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


async def test_on_error_tells_check_failure_without_error_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """チェックで止められたとき、条件を満たしていないことを本人にだけ知らせ、ERROR ログを出さないことを確認する。

    Args:
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    bot = Bot(dev_guild_id=None)
    interaction = _make_interaction(response_done=False)

    await bot.tree.on_error(interaction, app_commands.CheckFailure("check failed"))

    interaction.response.send_message.assert_awaited_once_with(
        CHECK_FAILURE_MESSAGE, ephemeral=True
    )
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            app_commands.MissingPermissions(["manage_messages"]),
            MISSING_PERMISSION_MESSAGE,
        ),
        (app_commands.MissingRole("Admin"), MISSING_PERMISSION_MESSAGE),
        (
            app_commands.MissingAnyRole(["Admin", "Moderator"]),
            MISSING_PERMISSION_MESSAGE,
        ),
        (
            app_commands.BotMissingPermissions(["manage_messages"]),
            BOT_MISSING_PERMISSION_MESSAGE,
        ),
        (app_commands.CheckFailure("check failed"), CHECK_FAILURE_MESSAGE),
    ],
    ids=[
        "missing_permissions",
        "missing_role",
        "missing_any_role",
        "bot_missing_permissions",
        "other_check_failure",
    ],
)
def test_error_message_for_check_failures(
    error: app_commands.CheckFailure, expected: str
) -> None:
    """チェックで止められたとき、原因が実行者の権限やロールか、bot の権限か、それ以外かでメッセージが分かれることを確認する。

    Args:
        error (app_commands.CheckFailure): チェックで発生した例外。
        expected (str): ユーザーに返すはずのメッセージ。
    """
    assert error_message_for(error) == expected


@pytest.mark.parametrize("text", ["こんにちは", "help"])
async def test_ignores_messages_mentioning_bot(
    text: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """bot へのメンション付きメッセージに返信せず、ERROR ログも出さないことを確認する。

    discord.py の既定では、メンションに続く文字列がテキストコマンドとして処理される。

    Args:
        text (str): メンションに続けて送られる文字列。
        monkeypatch (pytest.MonkeyPatch): ログイン済みの bot のユーザーを再現するための pytest フィクスチャ。
        caplog (pytest.LogCaptureFixture): 出力されたログを確かめるための pytest フィクスチャ。
    """
    monkeypatch.setattr(Bot, "user", MagicMock(id=999))
    message = MagicMock(content=f"<@999> {text}", attachments=[], guild=None)
    message.author.bot = False
    message.channel.send = AsyncMock()

    async with Bot(dev_guild_id=None) as bot:
        await bot.on_message(message)
        # エラー時のログは別タスクで出るため、そのタスクに実行の順番を回す
        await asyncio.sleep(0)

    message.channel.send.assert_not_awaited()
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]
