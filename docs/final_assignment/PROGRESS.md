# 最終課題 PJT04 の作業メモ

AIエンジニアリング実践講座 2026 最終課題 PJT04「Slack監視Appの違反検知の精度向上と多言語対応」の作業の記録である。
作業を再開するときは、まずこのファイルを読む。

このリポジトリは公開で提出するので、評価データの投稿の本文や、評価結果の1件ごとの内容はここに書かない。

## 前提

- 納期は 2027年3月1日（月）12:00。提出物は説明資料のPDFと、このリポジトリのURLである。
- 作業ブランチは `final-assignment`。`main` は元のリポジトリ `matsuolab/lecture_slack_inspection` と同じ状態に保つ。
- remote は `origin` が自分のフォーク、`upstream` が元のリポジトリである。

## 手元の環境

- Python の仮想環境はリポジトリ直下の `.venv` で、Python 3.12 である。
  - 作り方は `uv venv --python 3.12 .venv` のあと `uv pip install --python .venv/Scripts/python.exe -r requirements.txt -r lambda/requirements.txt pyyaml`。
  - テストは `.venv/Scripts/python.exe -m pytest tests/ -q`。
- 評価データは `evals/promptfoo/datasets/` に置く。このフォルダは `.gitignore` 済みで、commit しない。
  - 配布元は講座の Google ドライブの「01_発注書・データセット」の中の PJT04 フォルダである。
  - `datasets/raw/` に配布物を展開し、`eval_posts.csv` と `violating_article_legend.csv` を `datasets/` に複製してから `load_dataset.py` で `testcases.yaml` に変換する。
- 評価の結果は `evals/promptfoo/output/` に出す。ここも commit しない。
- promptfoo は `evals/` で `npm install` して入れる。新しい npm だと `package-lock.json` が書き換わるので、commit せずに `git checkout -- evals/package-lock.json` で戻す。
- Bedrock 版の評価は、Git Bash で `evals/promptfoo` に移って次のように実行する。プロバイダーは1つずつ回す。2つを同時に回すと、`summarize.py` が2回の繰り返しとして集計してしまうためである。

```bash
export AWS_PROFILE=lecture-practical-ai-engineering
export PROMPTFOO_PYTHON="C:/Users/denjo/lecture_slack_inspection/.venv/Scripts/python.exe"
export PROMPTFOO_DISABLE_TELEMETRY=1 PYTHONIOENCODING=utf-8
npx promptfoo eval --filter-providers bedrock-nova-lite --no-cache -o output/baseline_lite.json
../../.venv/Scripts/python.exe -X utf8 summarize.py output/baseline_lite.json
```

## 済んだこと

- 2026-12-09：フォークと clone。既存のテストは 170 件すべて通った。
- 2026-12-09：評価データを確認した。
  - 本体は 354 件で、6言語に58件ずつと言語混在が6件ある。警告すべき投稿が153件、警告しない投稿が201件である。
  - 同梱の `PJT04_追加データ.json` の16件は、本体の日本語の投稿と同じ内容だった。新しいデータではない。
  - `evals/README.md` には 258 件と書かれているが、配布されたデータは 354 件である。
  - `load_dataset.py` での変換は通った。

- 2026-12-09：AWS の SSO でログインし、Nova Micro と Lite を呼べることを確かめた。
  - プロファイルは `lecture-practical-ai-engineering`、リージョンは us-east-1 である。
  - ログインが切れていたら `aws sso login --use-device-code --profile lecture-practical-ai-engineering` を実行する。
- 2026-12-09：判定に Bedrock 方式を足した。
  - `DETECTION_MODE=bedrock` で、経路B と同じ処理を Bedrock の Converse API で動かす。
  - `lambda/common/bedrock_client.py` が、openai と同じ `chat.completions.create` の呼び方を受け付ける。判定の処理は OpenAI 版と同じコードを通るので、モデルの違いだけを比べられる。
  - Converse API には OpenAI の `json_schema` に当たる指定がないので、応答の本文から JSON を取り出している。
  - temperature は 0 にした。
  - テストを `tests/unit/test_bedrock_detection.py` に足した。全183件が通る。

- 2026-12-09：全354件を Nova Lite と Micro で1回ずつ測った。結果は `evals/promptfoo/output/baseline_lite.json` と `baseline_micro.json` にある。

| 方式 | 取りこぼし | 誤検知 | 再現率 | 適合率 | 判定の失敗 | 1投稿あたりの費用 | 判定時間の中央値 |
|---|---|---|---|---|---|---|---|
| OpenAI 版（発注書の参考値） | 9 | 48 | 0.941 | 0.750 | 不明 | 0.000475ドル | 不明 |
| Nova Lite | 10 | 12 | 0.935 | 0.923 | 0 | 0.000204ドル | 1.21秒 |
| Nova Micro | 21 | 9 | 0.863 | 0.936 | 0 | 0.000120ドル | 0.89秒 |

  - どちらのモデルも、スワヒリ語の取りこぼしが突出して多い。Lite で7件、Micro で10件で、Lite の再現率は 0.720 である。ほかの言語の取りこぼしは0〜1件である。
  - Lite の取りこぼしは「明確な違反」に集中し、誤検知は「紛らわしい（安全）」に集中している。
  - Lite の誤検知12件のうち4件は「違反の報告」、つまり受け取った勧誘を運営に知らせる投稿である。
  - 6言語の判定がそろったシナリオは、Lite で58件中46件である。

## 次にやること

1. ベースラインとする Nova のモデルを Lite と Micro から選ぶ。
2. 発注書の OpenAI 版の参考値が、配布された354件で測ったものかを確かめる。`evals/README.md` は258件としており、版が違う可能性がある。必要なら質問フォームで聞く。
3. 同じ条件で2〜3回測り、判定のぶれを確かめる。
4. `lambda/app_inspect/handler.py` と `app_batch` で、Bedrock 方式のときに `BedrockChatClient` を使うようにする。CDK の IAM に `bedrock:InvokeModel` を足す。

## 決めたこと

まだない。

## 気づいたこと

- 本番のコードは、LLM の呼び出しに失敗すると何も知らせずに「違反なし」を返す。任意要件 O-4 と O-8 の題材になる。
- 発注書の OpenAI 版の参考値は、取りこぼし9件、誤検知48件、再現率0.941、適合率0.750、1投稿あたり0.000475ドルである。
