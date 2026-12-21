import os

# core.config は import 時に設定を読み込み、トークンが必須のため、import より前に設定する
os.environ["APP_ENV"] = "test"
os.environ["DISCORD__TOKEN"] = "dummy-token"
