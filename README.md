<!-- omit in toc -->
# Python Project Template

Python プロジェクトのテンプレートです。ログ出力・環境別設定の共通基盤を含みます。

<!-- omit in toc -->
## 目次
- [開発環境](#開発環境)
- [セットアップ](#セットアップ)
- [実行方法](#実行方法)
- [環境変数設定](#環境変数設定)
- [テストの実行](#テストの実行)
- [開発時の環境切り替え](#開発時の環境切り替え)
- [補足](#補足)
  - [git設定](#git設定)
  - [仮想環境作成](#仮想環境作成)



## 開発環境

- Windows 11 Home: 25H2
- [python](https://www.python.org/downloads/): 3.13.4
- [VSCode](https://code.visualstudio.com/): 1.101.0


## セットアップ

**1. プロジェクトフォルダをコピー**
```bash
# コピー先のフォルダに移動しておく
git clone <gitのURL>
```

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

## 実行方法

```bash
# 仮想環境の有効化
.venv\Scripts\activate

# プログラム実行
python src/main.py
```

## 環境変数設定

`.env.example` をコピーして `.env` を作成し、プロジェクトに応じて編集してください。

```bash
copy .env.example .env
```

項目は以下の通りです。  
| 変数        | 説明                                     |
| :---------- | :--------------------------------------- |
| APP_ENV     | 実行環境 (development, production, test) |

## テストの実行

pytest を使用してテストを実行します。

```bash
# 全テストを実行
pytest

# 特定のテストファイルのみ実行
pytest tests/test_config.py
```

## 開発時の環境切り替え

環境を切り替える場合は、`.env` ファイルの `APP_ENV` を変更するか、以下のコマンドで実行します。

```powershell
$env:APP_ENV='test'; python src/main.py
$env:APP_ENV='production'; python src/main.py
```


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

作成した仮想環境をvscode内で設定するには、下記手順で進めてください。

1. Ctrl + Shift + P でコマンドを表示させ、検索ボックスに "python: select interpreter" と入力して選択する。
2. 「インタープリター パスを入力…」を選択する。
3. ./venv/<仮想環境名> の絶対パスを入力。

正常であれば、インタープリタの選択の候補に、<仮想環境名> の名前で追加されます。