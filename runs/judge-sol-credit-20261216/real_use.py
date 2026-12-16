"""실사용 판정 기록(11-20 가성비가 기본이 된 뒤)으로 문서 작업 한 건의 비용과 한 달 사용량을 추정한다.

- 문서 작업 = 같은 문서의 판정이 3시간 넘게 비지 않은 묶음(`judge_layer2.WORK_GAP_S` 와 같은 기준)
- sol 로 실제 돈 호출(Codex 구독)은 기록된 토큰에 API 단가를 곱함 — 캐시가 맞지 않아 입력은 전액 단가
- Claude 로 돈 호출은 종류(문맥)마다 입력 1토큰당, 출력 중앙값 비율로 sol 토큰을 추정함(`--ratio` 로 측정값을 줄 수 있음)

    python -X utf8 runs/judge-sol-credit-20261216/real_use.py
"""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import judge_layer2 as judge  # noqa: E402

SINCE = "2026-11-20"
IN, OUT = 2.0, 10.0      # gpt-6.2-sol 달러 / 100만 토큰(llm_playbook/models.json openai_api.prices)


def kind(r: dict) -> str:
    c = str(r.get("context") or "")
    return "consistency" if c == "consistency" else "rejudge" if "fixed" in c else "first"


def q(v: list[float], p: float) -> float:
    v = sorted(v)
    return v[min(len(v) - 1, int(p * len(v)))]


def main() -> None:
    rows = [json.loads(x) for x in Path(judge.LOG).open(encoding="utf-8") if x.strip()]
    rows = sorted((r for r in rows if r["at"] >= SINCE and r.get("ok")), key=lambda r: r["when"])
    by = collections.defaultdict(list)
    for r in rows:
        by[("sol" if "sol" in str(r.get("model")) else "claude", kind(r))].append(r)
    print("종류별 호출 — 수 · 입력 중앙값 · 출력 중앙값 · 출력 평균 · 초 중앙값")
    for k, v in sorted(by.items()):
        print(" ", k, len(v), round(statistics.median(judge.input_total(r) for r in v)),
              round(statistics.median(r.get("output_tokens") or 0 for r in v)),
              round(statistics.mean(r.get("output_tokens") or 0 for r in v)),
              round(statistics.median(r.get("seconds") or 0 for r in v), 1))
    jobs, last = [], {}
    for r in rows:
        g = last.get(r["key"])
        if g is None or r["when"] - g["t"] > judge.WORK_GAP_S:
            g = {"t": 0, "rows": [], "doc": r["doc"]}
            jobs.append(g)
            last[r["key"]] = g
        g["t"] = r["when"]
        g["rows"].append(r)
    groups = collections.defaultdict(list)
    for g in jobs:
        vendors = {"sol" if "sol" in str(r.get("model")) else "claude" for r in g["rows"]}
        groups["+".join(sorted(vendors))].append(g)
    for name, gs in groups.items():
        usd = [sum(judge.input_total(r) * IN + (r.get("output_tokens") or 0) * OUT for r in g["rows"]) / 1e6 for g in gs]
        was = [sum(r.get("cost_usd") or 0 for r in g["rows"]) for g in gs]
        print(f"{name}: 문서 작업 {len(gs)}건 · 호출 {sum(len(g['rows']) for g in gs)} · "
              f"기록된 토큰 × sol 단가 중앙값 {q(usd, .5):.2f} · 90번째 {q(usd, .9):.2f} · 합 {sum(usd):.2f}달러 · "
              f"기록된 환산 비용 합 {sum(was):.2f}달러")
    days = {r["at"][:10] for r in rows}
    print(f"기록이 있는 날 {len(days)}일 · {min(days)} ~ {max(days)} · 문서 작업 {len(jobs)}건")


if __name__ == "__main__":
    main()
