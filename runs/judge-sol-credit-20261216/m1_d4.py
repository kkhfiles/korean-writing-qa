"""M1 — 사용자가 짚은 표현(D4 운반 문서)으로 첫 판정을 잰다. 기준 opus-low(구독) · 후보 sol-*(GPT 크레딧).

11-04 측정 도구(`runs/bench-external-20261031/bench_ledger.py`)와 같은 채점(`probe_layer2_kinds.score`)과 같은 행 모양.
묶음 하나가 실패해도 그 회를 버리지 않고 실패를 센다. 크레딧 예산에 닿으면(`BudgetStop`) 그 자리에서 멈춘다.

    python -X utf8 runs/judge-sol-credit-20261216/m1_d4.py --arms opus-low --reps 3
    python -X utf8 runs/judge-sol-credit-20261216/m1_d4.py --arms sol-high,sol-medium,sol-low --reps 3
"""
from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "scripts"))
import sol_credit  # noqa: E402

OUT = sol_credit.DATA / "m1"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def counting(client, tally: dict):
    """묶음마다 실패를 세고 빈 답으로 이어 간다 — 예산 멈춤만 위로 올린다."""
    call, parse = client

    def wrapped(**kw):
        t = time.time()
        try:
            r = call(**kw)
        except sol_credit.BudgetStop:
            raise
        except Exception as e:  # noqa: BLE001
            tally["failures"].append(f"{type(e).__name__}: {e}"[:300])
            return {"text": "", "model": None, "cost_usd": 0.0, "usage": {}, "stop_reason": "error"}
        tally["sec"].append(round(time.time() - t, 1))
        return r
    return wrapped, parse


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--max-tokens", type=int, default=12000)
    a = ap.parse_args()
    os.environ["KOREAN_QA_FIX_SCOPE"] = "narrow"     # 11-03 부터 판정기 기본값
    probe = load("probe", REPO / "scripts/probe_layer2_kinds.py")
    ledger = load("bench_ledger", REPO / "runs/bench-external-20261031/bench_ledger.py")
    doc = probe.CARRIER.read_text(encoding="utf-8")
    items = probe.planted() + probe.held_out()
    real_load = probe.load_client
    OUT.mkdir(parents=True, exist_ok=True)
    for rep in range(a.reps):
        for arm in a.arms.split(","):
            f = OUT / f"{arm}-{rep}.json"
            if f.exists():
                continue
            vendor, _, effort = arm.partition("-")
            tally = {"failures": [], "sec": []}
            if vendor == "sol":
                probe.load_client = lambda backend="claude": counting(sol_credit.client(), tally)
                kw = {"backend": "openai", "model": arm}
            else:
                probe.load_client = lambda backend="claude": counting(real_load(backend), tally)
                kw = {"backend": "claude", "model": vendor, "effort": effort or None}
            sol_credit.TAG["arm"] = f"m1:{arm}:{rep}"
            t = time.time()
            try:
                out = probe.run_arm("guided", timeout=600.0, document=doc, items=items,
                                    max_tokens=a.max_tokens, **kw)
            except sol_credit.BudgetStop as e:
                print(f"⛔ 크레딧 예산에 닿아 멈춤 — {e}", flush=True)
                return 5
            r = ledger.row(arm, rep, out, time.time() - t)
            r.update({"failures": len(tally["failures"]), "failure_msgs": tally["failures"],
                      "call_sec": tally["sec"], "model": out.get("model"), "carrier_sha": out.get("carrier_sha"),
                      "at": time.strftime("%Y-%m-%dT%H:%M:%S")})
            f.write_text(json.dumps({"row": r, "rows": out["rows"], "findings": out["findings"],
                                     "usage": out.get("usage")}, ensure_ascii=False, indent=1, default=str),
                         encoding="utf-8")
            print(json.dumps({k: r[k] for k in ("arm", "rep", "tight", "total", "uncited", "said", "extra",
                                                "cost_usd", "sec", "calls", "truncated", "failures", "model")},
                             ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
