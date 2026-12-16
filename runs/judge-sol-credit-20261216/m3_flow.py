"""M3 — 섞은 흐름 전체(0회차부터 끝까지, 재판정 함정 심음)를 sol-high 로 돈다. 기준(가성비)은 bench_loop CLI 그대로.

    # 기준 — 첫 opus low, 재판정 sonnet medium(Claude 구독)
    python -X utf8 scripts/bench_loop.py --out <DATA>/m3 run balanced --policy session --traps --times 3 \
        --first-model opus --first-effort low --rejudge-model sonnet --rejudge-effort medium
    # 후보 — 첫 판정과 재판정 모두 sol-high(GPT 크레딧)
    python -X utf8 runs/judge-sol-credit-20261216/m3_flow.py --times 3
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "scripts"))
import sol_credit  # noqa: E402
import bench_loop  # noqa: E402

OUT = sol_credit.DATA / "m3"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--times", type=int, default=3)
    ap.add_argument("--model", default="sol-high")
    a = ap.parse_args()
    name = a.model
    flagged, clean = bench_loop.load_samples(0)
    with bench_loop.locked(OUT / name):
        for i in range(a.times):
            if not sol_credit.spent_today()["ok"]:
                print("⛔ 크레딧 오늘 예산 넘음 — 멈춤", flush=True)
                return 5
            folder = OUT / name / datetime.now().strftime("%Y%m%d-%H%M%S")
            print(f"── {i + 1}/{a.times} · {folder}", flush=True)
            sol_credit.TAG["arm"] = f"m3:{name}:{folder.name}"
            got = bench_loop.run_session(folder, flagged, clean, bench_loop.load_edits(), "batch", 60,
                                         backend=sol_credit.client(), echo=lambda s: print(s, flush=True),
                                         traps=bench_loop.load_traps(), model=a.model, first_model=a.model)
            print(json.dumps(got["total"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
