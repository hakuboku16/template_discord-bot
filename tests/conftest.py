import contextlib
import os
import tempfile

# 設定グループを追加したら、その接頭辞も追加する
SETTINGS_ENV_PREFIXES: tuple[str, ...] = ("DISCORD__", "LOG__")

# 開発者のシェルに設定が残っていると、既定値を確認するテストが失敗する
for name in list(os.environ):
    if name.startswith(SETTINGS_ENV_PREFIXES):
        del os.environ[name]

# core.config は import 時に設定を読み込み、トークンが必須のため、import より前に設定する
os.environ["APP_ENV"] = "test"
os.environ["DISCORD__TOKEN"] = "dummy-token"

# settings は最初の import で一度だけ作られるため、.env のない場所で先に import し、開発者の .env を読ませない
with tempfile.TemporaryDirectory() as empty_dir, contextlib.chdir(empty_dir):
    import core.config  # noqa: F401
