from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from bot import Bot, find_extensions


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


def test_find_extensions_includes_ping() -> None:
    """cogs 配下のモジュールが拡張として列挙されることを確認する。"""
    assert "cogs.ping" in find_extensions()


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


async def test_setup_hook_registers_and_syncs_commands() -> None:
    """setup_hook で /ping が登録され、同期まで行われることを確認する。"""
    bot = Bot(dev_guild_id=None)
    bot.tree.sync = AsyncMock(return_value=[])

    await bot.setup_hook()

    assert bot.tree.get_command("ping") is not None
    bot.tree.sync.assert_awaited_once_with()
