<!-- omit in toc -->
# Discord Bot Template

Discord bot のテンプレートです。discord.py によるスラッシュコマンドの土台(`/ping` のサンプル付き)と、ログ出力・環境別設定の共通基盤を含みます。

<!-- omit in toc -->
## 目次
- [開発環境](#開発環境)
- [フォルダ構成](#フォルダ構成)
- [セットアップ](#セットアップ)
- [Discord 側の準備](#discord-側の準備)
- [環境変数設定](#環境変数設定)
  - [設定の追加](#設定の追加)
- [実行方法](#実行方法)
  - [Docker で起動する場合](#docker-で起動する場合)
- [エラーの通知](#エラーの通知)
- [スラッシュコマンドの追加](#スラッシュコマンドの追加)
  - [開発用ギルドのコマンドの削除](#開発用ギルドのコマンドの削除)
- [特権インテントの追加](#特権インテントの追加)
- [データの保存](#データの保存)
- [テストの実行](#テストの実行)
  - [コードの検査と整形](#コードの検査と整形)
  - [GitHub での自動チェック](#github-での自動チェック)
- [開発時の環境切り替え](#開発時の環境切り替え)
- [補足](#補足)
  - [git設定](#git設定)
  - [仮想環境作成](#仮想環境作成)



## 開発環境

- Windows 11 Home: 25H2
- [python](https://www.python.org/downloads/): 3.13.4
- [VSCode](https://code.visualstudio.com/): 1.101.0


## フォルダ構成

```text
.
├── .github/             # GitHub での自動チェックの設定
├── src/
│   ├── main.py          # エントリーポイント
│   ├── bot.py           # Bot 本体(Cog の自動読み込みと同期)
│   ├── cogs/            # スラッシュコマンド(1ファイル = 1コマンド)
│   │   └── ping.py
│   └── core/            # 設定とログの共通基盤
│       ├── config.py
│       ├── logger.py
│       └── webhook_handler.py # エラーログを Discord に送る処理
├── tests/
├── logs/                # ログの出力先
├── data/                # bot が保存するデータの置き場所
├── .env.example         # 環境変数の雛形(git で管理する)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt     # 実行用パッケージ
└── requirements-dev.txt # 開発用パッケージ(テスト用を含む)
```

Cog とは、discord.py でコマンドなどの機能をひとまとめにするクラスです。このテンプレートでは、1ファイルに1つの Cog と1つのスラッシュコマンドを置きます。


## セットアップ

**1. プロジェクトフォルダをコピー**
```bash
# コピー先のフォルダに移動しておく
git clone <テンプレートのURL> <プロジェクト名>
cd <プロジェクト名>

# push 先がテンプレートのままなので外す
git remote remove origin
```
自分のリポジトリを作ったら、`git remote add origin <自分のリポジトリのURL>` で push 先を登録してください。

**2. 仮想環境の作成**
```bash
# コピーしたフォルダに移動しておく
python -m venv .venv
```

**3. 仮想環境の有効化**
```bash
.venv\Scripts\activate
```

**4. 依存パッケージのインストール**
```bash
# 開発時(テスト用パッケージを含む)
pip install -r requirements-dev.txt

# 実行のみの場合
pip install -r requirements.txt
```

## Discord 側の準備

bot を動かすには、Discord 側でアプリ(bot のアカウント)を作り、トークンを取得してサーバーに招待する必要があります。画面の表示は変更されることがあるため、細かい文言は [Discord Developer Portal](https://discord.com/developers/applications) 上で確認してください。

1. Developer Portal で「New Application」からアプリを作成する。
2. 「Bot」の設定画面でトークンを取得する(「Reset Token」で表示される)。
3. 「OAuth2」の URL Generator で、スコープに `bot` と `applications.commands` を選んで招待 URL を作る。
4. 招待 URL をブラウザで開き、bot を参加させたいサーバーに招待する。

トークンは bot を操作できてしまう秘密情報です。`.env` にだけ書き、他人に見せたりコードに書き込んだりしないでください。git で管理するのは `.env.example` だけです。

**開発用ギルド ID の取り方**  
ギルドとは Discord のサーバーのことです。Discord のユーザー設定で開発者モードを有効にし、サーバーのアイコンを右クリックして「サーバー ID をコピー」を選ぶと取得できます。


## 環境変数設定

`.env.example` をコピーして `.env` を作成し、プロジェクトに応じて編集してください。

```bash
copy .env.example .env
```

項目は以下の通りです。  
| 変数                  | 必須 | 説明                                                                 |
| :-------------------- | :--- | :------------------------------------------------------------------- |
| APP_ENV               | 任意 | 実行環境 (development, production, test)。未設定なら development     |
| DISCORD__TOKEN        | 必須 | bot のトークン                                                       |
| DISCORD__DEV_GUILD_ID | 任意 | 開発用ギルドの ID。設定するとそのギルドだけにコマンドを同期します     |
| LOG__CONSOLE_LEVEL    | 任意 | コンソールに出すログレベル。未設定なら DEBUG(production は INFO)      |
| LOG__FILE_LEVEL       | 任意 | ファイルに出すログレベル。未設定なら INFO(production は WARNING)      |
| LOG__DIR_PATH         | 任意 | ログファイルの出力先フォルダ。未設定なら logs。`None` と書くとファイルに出力しません |
| LOG__ERROR_WEBHOOK_URL | 任意 | ERROR 以上のログを送る Webhook の URL。未設定なら送りません([エラーの通知](#エラーの通知)) |

同期とは、コードに書いたスラッシュコマンドの定義を Discord に反映する処理で、bot の起動時に自動で行われます。`DISCORD__DEV_GUILD_ID` を設定するとそのギルドだけに同期し(ほぼ即時に反映されます)、設定しなければ bot が参加している全サーバーに同期します(反映に時間がかかることがあります)。

`.env` は起動時のカレントディレクトリから読み込まれます。以降のコマンドは、すべてリポジトリ直下で実行してください。

値を空欄にした項目は、未設定として扱われます。`APP_ENV` や `DISCORD__DEV_GUILD_ID` を書き忘れていないかは、起動時にコンソールに出るログの `app_env` と同期先で確認できます(production の既定ではログファイルに残りません)。

値に `$` が含まれる場合は、`DB__PASSWORD='pa$word'` のように単一引用符で囲んでください。囲まないと、Docker で起動したときだけ `$word` が変数とみなされ、値から消えます。`${word}` のように波括弧が続く値は、囲んでもローカル実行で消えるため、使わないでください。

### 設定の追加

設定は `src/core/config.py` で、`DiscordConfig` や `LogConfig` のようなグループに分けて定義しています。環境変数の名前は `<グループ名>__<項目名>` です。`.env` に書くだけでは使えないため、先に `config.py` に項目を追加してください。

`LOG` や `DISCORD` のようにグループ名と同じ名前の環境変数があると、グループ全体の設定とみなされ、起動時に `SettingsError` になります。その場合は、その環境変数を消すか、グループ名を変えてください。

**既存のグループに項目を追加する場合**  
たとえば `DiscordConfig` に次の1行を追加すると、`.env` に `DISCORD__WELCOME_CHANNEL_ID=<値>` と書けるようになり、コードからは `settings.discord.welcome_channel_id` で参照できます。
```python
welcome_channel_id: int | None = None
```

**新しいグループを追加する場合**
1. `config.py` にグループのクラスを追加する。
   ```python
   class DatabaseConfig(BaseModel):
       """データベース関連の設定グループ。"""

       model_config = ConfigDict(extra="forbid")

       url: SecretStr = Field(min_length=1)
   ```
2. `BaseAppSettings` に項目を追加する。
   ```python
   class BaseAppSettings(_AppEnvSettings):
       ...
       db: DatabaseConfig = Field(
           default_factory=lambda: DatabaseConfig.model_validate({})
       )
   ```
3. `.env` に `DB__URL=<値>` を書き、`.env.example` にも変数名を追記する。
4. 使う側では `from core.config import settings` で読み込み、`settings.db.url.get_secret_value()` で値を取り出す。

`SecretStr` は、ログなどに出力しても値が `**********` と表示される型です。トークンやパスワードに使います。

既定値のない項目は必須になり、`.env` にないと起動時にエラーになります。必須の項目を追加したときは、テスト用のダミー値を `tests/conftest.py` にも追加してください。新しいグループを追加したときは、手元の環境変数がテストに影響しないよう、`tests/conftest.py` の `SETTINGS_ENV_GROUPS` にも `DB` のようにグループ名を追加してください。

`extra="forbid"` を付けたグループでは、`DISCORD__DEV_GUILDID` のように項目名を書き間違えると起動時にエラーになります。グループ名の書き間違いは検出されず、無視されます。

## 実行方法

```bash
# 仮想環境の有効化
.venv\Scripts\activate

# プログラム実行
python src/main.py
```

起動後、bot を招待したサーバーで `/ping` を実行すると `Pong! 12ms` のように応答が返ります。コマンドが表示されない場合は、同期が終わるまで少し待ってから Discord を再読み込みしてください。

起動時に `PyNaCl` と `davey` がないという警告が出ますが、音声機能を使わなければ問題ありません。

### Docker で起動する場合

Linux では、初回の起動前に `logs/` と `data/` の所有者を変更してください。bot はコンテナ内で一般ユーザー(UID 1000。UID は Linux がユーザーを区別する番号)として動くため、所有者が違うとファイルを書き込めず、起動に失敗します。

```bash
sudo chown -R 1000:1000 logs data
```

rootless Docker(root 権限なしで動かす Docker)では、コンテナの UID 1000 がホストの別の UID に対応するため、この方法では書き込めません。所有者は変更せず、`docker-compose.yml` の `app` に `user: "0:0"` を追加してください。rootless Docker では、コンテナの root はホストで Docker を動かしているユーザーに対応します。

`.env` を作成したうえで、次のコマンドを実行します。`docker-compose.yml` が `.env` を読み込むため、`.env` がないとエラーになります。

```bash
docker compose up -d --build
```

`src/` はイメージにコピーされるため、コードを変更したときも同じコマンドでビルドし直してください。ログは `logs/` に出力され、時刻は `docker-compose.yml` の `TZ` で日本時間にしています。ログファイルは 10MB ごとに切り替わり、古いものは5つまで残ります。`docker compose logs` で見られるログは、10MB × 3 ファイルまで保持します。

**停止したときの動き**
- トークンの間違いや設定の誤りなどで起動に失敗したときは、エラーをログに出して止まり、再起動しません。`docker compose logs` で原因を確認し、直してから `docker compose up -d --build` で起動し直してください。
- インターネットに接続できない、Discord 側で障害が起きている、アクセスが多すぎて Discord に一時的に拒否された(HTTP 429)、Cog の読み込み中に外部のサービスにつながらなかったなど、通信の問題で起動できないときは、つながるまで最長1分の間隔で再起動を繰り返します。
- 一度起動した後に異常終了したときと、PC や Docker を再起動したときは、自動で起動し直します。
- bot を止めたままにするときは `docker compose down` を使ってください。`docker compose stop` で止めた bot は、PC や Docker を再起動すると動き出します。

再起動しない失敗では、Docker に再起動させないために、エラーでも終了コードを 0 にしています(`src/main.py`)。

常時稼働させる場合は、`.env` を次のようにしてください。`.env.example` をコピーしたままだと、開発用の設定(コンソールに DEBUG ログを出す)で動きます。
- `APP_ENV` を `production` にする。
- `DISCORD__DEV_GUILD_ID` を消すかコメントアウトする。設定したままだと、そのギルドにしかコマンドが同期されません。開発に使った bot アプリをそのまま本番でも使う場合は、消す前に[開発用ギルドのコマンドを削除](#開発用ギルドのコマンドの削除)してください。

## エラーの通知

ERROR 以上のログを、コンソールとログファイルに加えて、指定した Discord のチャンネルにも送れます。送信には Webhook(URL にデータを送るだけで、bot を使わずにチャンネルへ投稿できる Discord の機能)を使うため、bot が起動に失敗したときや異常終了したときにも届きます。

1. 通知を受け取るチャンネルの「チャンネルの編集」→「連携サービス」→「ウェブフック」でウェブフックを作り、URL をコピーする。
2. `.env` に `LOG__ERROR_WEBHOOK_URL=<コピーした URL>` を書き、bot を起動し直す。Docker で動かしている場合は、`docker compose up -d` でコンテナを作り直す。`docker compose restart` では `.env` の変更が反映されない。

**注意**
- URL は秘密情報です。知っている人は誰でもそのチャンネルに投稿できるため、トークンと同じく `.env` にだけ書いてください。
- エラー文には、ファイルのパスや入力された値など、内部の情報が含まれることがあります。管理者だけが見られるチャンネルを使うことを勧めます。

**届かないログ**
- `.env` の書き間違いや `src/bot.py` の文法エラーなどで、ログの準備が終わる前に起動に失敗したときのログ。
- ネットワークが切れている間のログ。後から送り直すこともありません。
- 短時間に大量のエラーが出て、Discord の送信制限にかかったときのログ。
- 一時的な切断のログ。discord.py が自動で再接続するため、通知しません。

2000文字を超えるログは、中間を省略して送ります。すべてのログの全文は、ログファイルかコンソールで確認してください。

## スラッシュコマンドの追加

1. `src/cogs/ping.py` をコピーして `src/cogs/<コマンド名>.py` を作る。ファイル名はコマンド名にそろえる。
2. クラス名 `Ping` を書き換える。ファイル末尾の `setup()` の中にも同じ名前があるので、両方とも変える。
3. `@app_commands.command` の `name` と `description`、メソッド名、処理の内容を書き換える。
4. bot を再起動する。追加したファイルは自動的に読み込まれ、同期される。

クラス名が他のコマンドと重複していると、起動時に `Cog named 'Ping' already loaded` というエラーになります。`_` で始まるファイルは読み込まれません。

コマンドが失敗すると、`src/bot.py` の共通処理がログを出し、実行した人にエラーメッセージを返します。`@<メソッド名>.error` などで個別のエラー処理を書いたコマンドでは共通処理が動かないため、ログの出力とユーザーへの返信をその中で行ってください。

bot はスラッシュコマンド専用で、`!ping` やメンションで呼び出すテキストコマンドには反応しません。

**注意**  
1つの bot アプリを本番(全サーバーへの同期)と開発(ギルドへの同期)の両方で使うと、開発用ギルドではコマンドが2重に表示されます。開発用には、本番とは別の bot アプリを作成することを勧めます。

### 開発用ギルドのコマンドの削除

開発用ギルドに同期したコマンドは、`DISCORD__DEV_GUILD_ID` を消して全サーバーへの同期に切り替えても、Discord 側に残ります。残ったままだとコマンドが2重に表示され、後からコードで消したコマンドも表示され続けます。

削除するには、`.env` に `DISCORD__DEV_GUILD_ID` を残した状態で、仮想環境を有効にして次のコマンドを実行します。空のコマンド一覧をそのギルドに同期する処理で、全サーバーに同期したコマンドは消えません。

```bash
python -c "
import asyncio, sys
sys.path.insert(0, 'src')
import discord
from core.config import settings

async def main():
    guild = discord.Object(id=settings.discord.dev_guild_id)
    async with discord.Client(intents=discord.Intents.none()) as client:
        await client.login(settings.discord.token.get_secret_value())
        await discord.app_commands.CommandTree(client).sync(guild=guild)

asyncio.run(main())
print('deleted')
"
```

`deleted` と表示されたら、`DISCORD__DEV_GUILD_ID` を消すかコメントアウトしてください。設定したまま bot を起動すると、コマンドがもう一度そのギルドに同期されます。

## 特権インテントの追加

インテントとは、bot が Discord から受け取る情報の種類の指定です。そのうちメッセージの本文やメンバーの一覧などは特権インテントと呼ばれ、Developer Portal での許可も必要です。このテンプレートでは使っていません。使う場合は、次の順番で設定してください。

1. Developer Portal の「Bot」の設定画面で、「Privileged Gateway Intents」の必要な項目を有効にする。
2. `src/bot.py` の `Bot.__init__` を書き換える。メッセージの本文を受け取る場合は次のようになる。
   ```python
   intents = discord.Intents.default()
   intents.message_content = True
   super().__init__(
       command_prefix=commands.when_mentioned,
       intents=intents,
       tree_cls=BotCommandTree,
   )
   ```
3. bot を起動し、ログに `PrivilegedIntentsRequired` が出ていないことを確認する。

**注意**  
1 を忘れると、bot は `PrivilegedIntentsRequired` を出して停止します。1 を済ませてから起動し直してください。`docker-compose.yml` の `restart` を `always` や `unless-stopped` に変えると、このエラーでも再起動を繰り返します。Discord は[接続の開始を24時間に1000回までに制限](https://docs.discord.com/developers/events/gateway)していて、超えるとトークンがリセットされるため、変えないでください。

## データの保存

SQLite のデータベースなど、bot が書き込むファイルは `data/` に置いてください。コードからは `Path("data") / "bot.db"` のように指定します。Docker では、コンテナを作り直しても残るのは `data/` と `logs/` の中だけです。`data/` の中身は git で管理されません。

## テストの実行

pytest を使用してテストを実行します。

```bash
# 全テストを実行
pytest

# 特定のテストファイルのみ実行
pytest tests/core/test_config.py
```

### コードの検査と整形

ruff(Python のコードの問題を見つけ、書式をそろえるツール)を使用します。

```bash
# 問題を検出
ruff check .

# 書式をそろえる
ruff format .
```

### GitHub での自動チェック

GitHub に push すると、GitHub Actions(GitHub 上でコマンドを自動実行する機能)が `ruff check .`、`ruff format --check .`、`pytest` を実行します。このテンプレートから作ったリポジトリでも、設定なしで動きます。結果はリポジトリの「Actions」タブで確認できます。テストは Discord に接続しないため、トークンの登録は不要です。

`Dockerfile` の Python のバージョンを変えるときは、`.github/workflows/ci.yml` の `python-version` もそろえてください。

## 開発時の環境切り替え

環境を切り替える場合は、`.env` ファイルの `APP_ENV` を変更するか、以下のコマンドで実行します。

```powershell
$env:APP_ENV='test'; python src/main.py
$env:APP_ENV='production'; python src/main.py

# 切り替えを解除して、.env の値に戻す
Remove-Item Env:APP_ENV
```

`$env:` で設定した値はターミナルを閉じるまで残り、`.env` の値より優先されます。切り替えが終わったら `Remove-Item` で解除してください。


## 補足
### git設定
プロジェクトの変更履歴をgitで管理する場合、初コミットの際に「gitユーザーが未登録です」の旨のメッセージが出る場合があります。何かのサイトに登録するわけではなく、誰が変更したかを記録するために必要な情報です。ターミナルに下記情報を打ち込んで登録します。

```bash
# 設定
git config --local user.name <ユーザー名>
git config --local user.email <メールアドレス>

# 確認
git config --local --list
```

引数の `local` の他には次のような候補があります。必要に応じて変更してください。

|種類|対象範囲|
|:--|:--|
|system|全ユーザーの全リポジトリ|
|global|現ユーザーの全リポジトリ|
|local|現ユーザーの現リポジトリ|


### 仮想環境作成
そのプロジェクトで必要なモジュールのみで構成された環境を作成することで動作環境を軽くしたり、他のプロジェクトモジュールとの競合を防ぐために作成します。

```bash
# base環境
python -m venv <仮想環境名>
.\<仮想環境名>\Scripts\activate
```

依存モジュールは実行用の `requirements.txt` と開発用の `requirements-dev.txt` に分けて管理しています。開発用モジュールが入った仮想環境で `pip freeze > requirements.txt` を実行すると、pytest などの開発用モジュールまで `requirements.txt` に混ざるため、モジュールを追加する時は以下の手順で行ってください。

**実行用モジュールを追加する場合**  
一時的な仮想環境に実行用モジュールだけを入れて、`requirements.txt` を書き出します。
```powershell
python -m venv .venv-tmp
.venv-tmp\Scripts\python -m pip install -r requirements.txt <インストールしたいモジュール名>
.venv-tmp\Scripts\python -m pip freeze | Out-File -Encoding utf8 requirements.txt
Remove-Item -Recurse -Force .venv-tmp

# 開発用の仮想環境にも反映する
pip install -r requirements-dev.txt
```
Windows PowerShell 5.1 の `>` は UTF-16 でファイルを書き出すため、`Out-File -Encoding utf8` を使っています。

**開発用モジュールを追加する場合**
```bash
pip install <インストールしたいモジュール名>
pip freeze # 増えた行を requirements-dev.txt に追記する
```

pip installを行う場合は、そのモジュールが[安全か確認](https://snyk.io/advisor/python)してください。  
`PSSecurityException` が出る場合は、
```bash
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```
と打ち、実行ポリシーの変更を行ってください。

`.vscode/settings.json` で `.venv` を指定しているため、リポジトリ直下に `.venv` を作成すれば、VSCode が自動でそのインタープリターを使います。別の名前の仮想環境を使う場合は、Ctrl + Shift + P で "python: select interpreter" を選択し、その仮想環境の `Scripts\python.exe` を指定してください。