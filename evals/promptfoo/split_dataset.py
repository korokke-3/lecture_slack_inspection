#!/usr/bin/env python3
"""評価用データセットを、シナリオ単位で開発用（dev）と検証用（test）に分ける。

使い方（evals/promptfoo/ で）:
    python split_dataset.py datasets/eval_posts.csv [--out-dir datasets] [--test-ratio 0.5]

- 同じシナリオの対訳（6言語）は必ず同じ側に入れる。対訳の一方で調整し、もう一方で測ると、
  言語が違うだけの同じ投稿を見たことになり、過学習を見逃すため
- 警告すべきシナリオと警告しないシナリオを、それぞれ同じ割合で分ける（層化）。
  さらに投稿の種類（category）が片側に偏らないよう、category ごとに交互に割り振る
- 割り振りはシナリオ ID のハッシュで決める。乱数を使わないので、誰が何度実行しても同じ分け方になる
- 出力: dev.csv・test.csv（元と同じ列）。datasets/ は .gitignore 済みなので commit されない

改善の設計と誤りの分析には dev だけを使い、test は最後の比較にだけ使う。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def split_scenarios(rows: list[dict], test_ratio: float = 0.5) -> dict[str, str]:
    """シナリオ ID → "dev" か "test" を返す"""
    scen: dict[str, dict] = {}
    for r in rows:
        sid = r["scenario_id"]
        is_v = str(r["is_violation"]).strip().lower() == "true"
        scen.setdefault(sid, {"is_v": is_v, "category": r.get("category", "")})

    assign: dict[str, str] = {}
    for label in (True, False):
        # category ごとにまとめ、category の中はハッシュ順に並べてから、全体を通して交互に割り振る
        by_cat: dict[str, list[str]] = defaultdict(list)
        for sid, s in scen.items():
            if s["is_v"] == label:
                by_cat[s["category"]].append(sid)
        ordered: list[str] = []
        for cat in sorted(by_cat, key=_h):
            ordered.extend(sorted(by_cat[cat], key=_h))
        n_test = round(len(ordered) * test_ratio)
        # 等間隔に test を選ぶ（例: 0.5 なら 1 つおき）
        step = len(ordered) / n_test if n_test else float("inf")
        test_idx = {int(i * step) for i in range(n_test)}
        for i, sid in enumerate(ordered):
            assign[sid] = "test" if i in test_idx else "dev"
    return assign


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--out-dir", type=Path, default=HERE / "datasets")
    ap.add_argument("--test-ratio", type=float, default=0.5)
    a = ap.parse_args()

    with open(a.dataset, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)
    assign = split_scenarios(rows, a.test_ratio)

    a.out_dir.mkdir(parents=True, exist_ok=True)
    for part in ("dev", "test"):
        sel = [r for r in rows if assign[r["scenario_id"]] == part]
        with open(a.out_dir / f"{part}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(sel)
        n_s = len({r["scenario_id"] for r in sel})
        n_v = sum(1 for r in sel if str(r["is_violation"]).strip().lower() == "true")
        print(f"{part}: シナリオ {n_s}・投稿 {len(sel)}（警告すべき {n_v}・警告しない {len(sel) - n_v}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
