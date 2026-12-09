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

## 済んだこと

- 2026-12-09：フォークと clone。既存のテストは 170 件すべて通った。
- 2026-12-09：評価データを確認した。
  - 本体は 354 件で、6言語に58件ずつと言語混在が6件ある。警告すべき投稿が153件、警告しない投稿が201件である。
  - 同梱の `PJT04_追加データ.json` の16件は、本体の日本語の投稿と同じ内容だった。新しいデータではない。
  - `evals/README.md` には 258 件と書かれているが、配布されたデータは 354 件である。
  - `load_dataset.py` での変換は通った。

## 次にやること

1. 講座の AWS 環境で、Bedrock の Amazon Nova Micro と Lite を呼べるか確かめる。
   - 手元には SSO のプロファイル `lecture-practical-ai-engineering` が設定済みで、リージョンは us-east-1 である。
   - ログインが切れていたら `aws sso login --profile lecture-practical-ai-engineering` を実行する。
2. `ViolationDetector` に Bedrock の方式を足す。発注書の指示どおり、経路B（通常の呼び出しで警告の要否と条文の候補を出す方式）を参考にする。
3. `evals/promptfoo/harness.py` と `promptfooconfig.yml` に Bedrock の方式を足し、少数の投稿で動作を確かめる。
4. 全件を測り、Bedrock 版のベースラインとする。OpenAI 版の参考値と言語別に比べる。

## 決めたこと

まだない。

## 気づいたこと

- 本番のコードは、LLM の呼び出しに失敗すると何も知らせずに「違反なし」を返す。任意要件 O-4 と O-8 の題材になる。
- 発注書の OpenAI 版の参考値は、取りこぼし9件、誤検知48件、再現率0.941、適合率0.750、1投稿あたり0.000475ドルである。
