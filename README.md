# 朝のAIニュース

通勤の10分で AI・テックの最新ニュースを定点観測するための自分専用ページ。
GitHub Actions が毎朝 6:30（日本時間）に記事を取りに行き、GitHub Pages を更新する。

- 追加のライブラリなし（Python 3.11 以上の標準ライブラリだけ）
- 取得に失敗したソースは飛ばして続行する（全ソース失敗のときだけ公開を止め、前日のページが残る）
- スマホ片手操作向け：カテゴリのタブは画面下・ダークモード自動切り替え
- ☆ を押した記事は「深掘り」リスト（画面上部）に集まる。URL の一括コピーができる
- 深掘りリストはその端末のブラウザ（localStorage）に保存される。端末間では共有されない

## ファイル構成

```
sources.toml                 取得元とタブの設定（ここだけ触れば足りる）
scripts/build.py             記事を取得して dist/ を作るスクリプト
src/index.html, app.js, style.css, icon.svg   画面
.github/workflows/update.yml 毎朝の自動実行と Pages への公開
dist/                        生成物（git には入れない）
```

## ローカルでの動作確認

Python 3.11 以上が必要。

```powershell
cd commute-news
python scripts/build.py
python -m http.server 8000 --directory dist
```

ブラウザで http://localhost:8000 を開く。
スマホの見え方はブラウザの開発者ツールのデバイス表示で確認できる。
`dist/index.html` はデータを中に埋め込んでいるので、ファイルを直接ダブルクリックしても表示できる。

ビルドのログには各ソースの結果が出る。

```
[ok]   Hacker News: 10 items
[ok]   OpenAI: 10 items
[skip] Example: HTTPError: HTTP Error 404: Not Found
```

## GitHub Pages の有効化手順

1. GitHub で新しいリポジトリを作る（例: `commute-news`）。
   無料プランで Pages を使うには **Public** にする必要がある。
   中身はニュースの見出しだけで、深掘りリストは自分の端末にしか保存されない。
2. このフォルダを push する。
   ```powershell
   git init
   git add .
   git commit -m "Initial commit"
   git branch -M main
   git remote add origin https://github.com/<ユーザー名>/commute-news.git
   git push -u origin main
   ```
3. リポジトリの **Settings → Pages** を開き、**Build and deployment → Source** を **GitHub Actions** にする。
4. **Actions** タブ → **Update news** → **Run workflow** で手動実行する。
   push したときにも自動で1回動くが、手順3より前だと失敗するので、そのときは手動でもう一度実行する。
5. 完了すると `https://<ユーザー名>.github.io/commute-news/` で見られる。
   スマホでは「ホーム画面に追加」しておくとアプリのように開ける。

### 自動実行について

- 毎日 21:30 UTC（日本時間 6:30）に実行する。GitHub の混雑で数分〜数十分遅れることがある。
  確実に出発前に間に合わせたいなら `update.yml` の cron を `0 21 * * *`（6:00）などに早める。
- リポジトリに 60 日間コミットがないと、GitHub が定期実行を自動で止める。
  止まる前にメールが届くので、Actions タブで **Enable workflow** を押せば再開する。
  ページ上部の最終更新が 36 時間より古いと赤字で警告が出る。

## 取得元の追加・削除

`sources.toml` を編集して push するだけでよい（push で自動的に再公開される）。

```toml
[[sources]]
name = "Google DeepMind"   # 画面に出るソース名
category = "official"      # [[categories]] の id のどれか
type = "rss"               # "rss"（RSS/Atom 自動判定）か "hackernews"
url = "https://deepmind.google/blog/rss.xml"
limit = 5                  # 省略すると settings.max_items_per_source
# enabled = false          # 一時的に止めるとき
```

- タブを増やすときは `[[categories]]` を足す。`sort = "rank"` はソースの並び順のまま（ランキング向け）、`"date"` は新しい順。
- Zenn はトピックごとにフィードがある：`https://zenn.dev/topics/<トピック名>/feed`（例: `claudecode`、`rag`、`openai`）。
- 同じ URL の記事が複数のソースに出た場合は、先に書いたソースのほうだけ表示する。

## デフォルトの取得元

| タブ | ソース | 取得方法 |
| --- | --- | --- |
| 海外トレンド | Hacker News 上位10件 | 公式API（Firebase） |
| 公式 | Anthropic | anthropic.com/news を変換した有志のRSS（公式RSSがないため） |
| 公式 | OpenAI | 公式RSS `openai.com/news/rss.xml` |
| 公式 | Google AI | 公式RSS `blog.google/technology/ai/rss/` |
| 国内 | Zenn（LLM / AI トピック） | 公式RSS |

Anthropic の有志フィードが止まった場合は、そのソースだけ飛ばされて画面下に「取得できなかったソース」と出る。
