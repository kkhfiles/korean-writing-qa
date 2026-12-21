"""M3 의 끝 문서를 지금 1층 검사기로 다시 센다 — 기준(12-16)과 후보(12-17) 사이에 검사기가 바뀌어 같은 판으로 견준다.

    python -X utf8 runs/judge-sol-credit-20261216/m3_recount.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import bench_loop  # noqa: E402
import sol_credit  # noqa: E402

for arm in ("balanced-b", "sol-high"):
    for run in sorted((sol_credit.DATA / "m3" / arm).glob("*/")):
        s = run / "summary.json"
        old = json.loads(s.read_text(encoding="utf-8"))["total"].get("1층 오류(끝)") if s.exists() else None
        start, _ = bench_loop.layer1(run / "start.md")
        end, _ = bench_loop.layer1(run / "bench.md")
        print(f"{arm} {run.name} · 완주 {s.exists()} · 처음 {start} · 끝 {end} · 그때 센 끝 {old}")
