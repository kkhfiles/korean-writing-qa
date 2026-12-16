"""GPT 프롬프트 캐시 확인 — 판정기 시스템 프롬프트(2만 4천 토큰 안팎)를 같은 앞부분으로 두 번 부르고 cached_tokens 를 본다.

`prompt_cache_key` 를 줄 때와 안 줄 때를 견준다(판정 묶음 호출에서 캐시가 한 번도 맞지 않아서).

    python -X utf8 runs/judge-sol-credit-20261216/cache_probe.py [--key kwqa-judge]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import sol_credit  # noqa: E402
from llm_playbook import credits  # noqa: E402
from llm_playbook.backends import openai_api  # noqa: E402

spec = importlib.util.spec_from_file_location("probe", REPO / "scripts/probe_layer2_kinds.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=None)
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--store", action="store_true", help="store true — 규칙 글만 보냄(공개 저장소의 판정 규칙)")
    ap.add_argument("--gap", type=float, default=3)
    ap.add_argument("--ttl", default=None, help="30m · 12h")
    a = ap.parse_args()
    model_id, _ = sol_credit.resolve("sol-low")
    system = probe.system_prompt().format(rules=probe.rules_for("guided"))
    for i in range(a.n):
        body = {"model": model_id, "instructions": system, "store": a.store, "reasoning": {"effort": "low"},
                "input": f"문서:\n\n  1 | 시험 문장 {i}입니다.\n", "max_output_tokens": 2000}
        if a.key:
            body["prompt_cache_key"] = a.key
        if a.ttl:       # 새 모델은 명시해야 캐시를 쓴다(공식 안내 「Prompt caching」의 prompt_cache_options.ttl)
            body["prompt_cache_options"] = {"ttl": a.ttl}

        def go(kp):
            d = openai_api.respond(body, key_path=kp, timeout=180)
            u = d.get("usage") or {}
            return {"text": "", "model": d.get("model"), "cost_usd": openai_api.cost(model_id, u), "id": d.get("id"),
                    "usage": u}
        t = time.time()
        r = credits.try_keys("openai", go)
        u = r["usage"]
        row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "arm": f"cache-probe:{a.key}", "ok": True,
               "sec": round(time.time() - t, 1), "returned_model": r["model"], "billing": r.get("billing"),
               "response_id": r["id"], "cost_usd": r["cost_usd"], "input_tokens": u.get("input_tokens"),
               "cached_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens"),
               "output_tokens": u.get("output_tokens"), "store": a.store, "usage_raw": u}
        sol_credit.log(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        time.sleep(a.gap)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
