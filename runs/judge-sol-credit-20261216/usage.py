"""크레딧 호출 기록(`calls.jsonl`)을 측정 칸마다 합친다 — 호출 · 실패 · 모델 · 과금 경로 · 금액 · 시간."""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import sol_credit  # noqa: E402


def main() -> None:
    rows = [json.loads(x) for x in sol_credit.CALLS.open(encoding="utf-8") if x.strip()]
    by = collections.defaultdict(list)
    for r in rows:
        by[":".join(str(r["arm"]).split(":")[:2])].append(r)
    for k, v in sorted(by.items()):
        ok = [r for r in v if r["ok"]]
        bad = [r for r in v if not r["ok"]]
        print(f"{k} · 호출 {len(v)} · 실패 {len(bad)} · 끊김 {sum(r.get('status') == 'incomplete' for r in ok)} · "
              f"모델 {sorted({r['returned_model'] for r in ok})} · 과금 {sorted({r['billing'] for r in ok})} · "
              f"{sum(r['cost_usd'] for r in ok):.3f}달러 · 호출당 초 중앙값 "
              f"{statistics.median(r['sec'] for r in ok) if ok else 0:.0f} · 캐시 {sum(r['cached_tokens'] or 0 for r in ok)}")
        for r in bad[:3]:
            print("   실패 —", r.get("error"))
    p = sol_credit.spent_today()
    print(f"오늘 장부 {p['spent_today_usd']} / {p['budget_usd']}달러 · ok={p['ok']}")


if __name__ == "__main__":
    main()
