"""측정 전용 — 2층 판정 호출을 GPT API 크레딧(biz 키)으로 보낸다. 판정기 기본 경로(`codex_http` 구독)는 건드리지 않는다.

- 키는 크레딧 장부가 고른다(`llm_playbook.credits.try_keys("openai", …)`) — 오늘 예산을 넘으면 장부가 키를 안 주고
  `NoCredit` 이 난다. 그때 구독이나 다른 모델로 넘기지 않고 `BudgetStop` 으로 멈춘다(교차 폴백 없음)
- 부른 결과마다 `calls.jsonl` 에 한 줄 — 응답의 모델 id, 사고 깊이, 토큰, 환산 비용, 과금 경로(api:<키>), 응답 id
- `sol-high` 같은 별칭은 `llm_playbook/models.json` 의 codex 표에서 모델 id 를 읽는다(코드에 모델 id 를 적지 않음)
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from llm_playbook import credits
from llm_playbook import models as lp_models
from llm_playbook.backends import openai_api

DATA = Path(os.environ.get("SOL_CREDIT_DATA") or Path.home() / ".local/share/korean-writing-qa/sol-credit-20261216")
CALLS = DATA / "calls.jsonl"
#: 출력 한도 바닥 — GPT 는 사고 토큰도 이 한도에 든다. 판정기가 주는 한도(8,000~12,000)가 낮으면 사고에서 끊긴다
MIN_OUTPUT = 16000
_lock = threading.Lock()
TAG = {"arm": None}


class BudgetStop(RuntimeError):
    """크레딧 장부가 키를 안 줌(오늘 예산 넘음 · 막힘) — 측정을 멈춘다."""


def resolve(alias: str) -> tuple[str, str | None]:
    """`sol-high` → (`gpt-6.2-sol`, `high`)."""
    name, _, effort = alias.partition("-")
    table = lp_models.codex_models()
    if name not in table:
        raise ValueError(f"codex 표에 없는 별칭 — {alias}")
    return table[name][0], (effort or None)


def spent_today() -> dict:
    rec = ((credits.section(credits.load(), "openai") or {}).get("keys") or {}).get("biz") or {}
    return credits.pace(rec, vendor="openai")


def log(row: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with _lock, CALLS.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def call(*, model: str, system: str, user: str, max_tokens: int = 8000, timeout: float = 600.0, **kw) -> dict:
    """판정기 · 탐침의 `call_messages` 와 같은 모양 — {text, model, cost_usd, usage, stop_reason, billing}."""
    model_id, effort = resolve(kw.get("effort_alias") or model)
    if kw.get("effort") and "-" not in model:
        effort = kw["effort"]
    limit = max(int(max_tokens or 0), MIN_OUTPUT)
    t = time.time()
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "arm": TAG["arm"], "alias": model, "model_id": model_id,
           "effort": effort, "max_output_tokens": limit, "system_chars": len(system or ""), "user_chars": len(user)}
    try:
        r = credits.try_keys("openai", lambda kp: openai_api.call(model_id, system, user, effort=effort,
                                                                  timeout=timeout, max_output_tokens=limit,
                                                                  key_path=kp))
    except credits.NoCredit as e:
        row.update({"ok": False, "sec": round(time.time() - t, 1), "error": str(e)[:300],
                    "failed": getattr(e, "failed", None)})
        log(row)
        if not getattr(e, "failed", False):
            raise BudgetStop(str(e)) from None
        raise RuntimeError(f"GPT 크레딧 호출 실패 — {e}") from None
    usage = r.get("usage") or {}
    stop = "max_tokens" if r.get("status") == "incomplete" else "end_turn"
    row.update({"ok": True, "sec": round(time.time() - t, 1), "returned_model": r.get("model"),
                "status": r.get("status"), "billing": r.get("billing"), "response_id": r.get("id"),
                "cost_usd": r.get("cost_usd"), "input_tokens": usage.get("input_tokens"),
                "cached_tokens": (usage.get("input_tokens_details") or {}).get("cached_tokens"),
                "output_tokens": usage.get("output_tokens"),
                "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
                "text_chars": len(r.get("text") or "")})
    log(row)
    # 판정기 기록(`judge.jsonl`)이 읽는 사용량 이름으로 옮긴다 — 캐시 읽기는 cache_read
    cached = int(row["cached_tokens"] or 0)
    u = {"input_tokens": int(usage.get("input_tokens") or 0) - cached, "cache_read": cached,
         "cache_read_input_tokens": cached, "cache_write": 0, "output_tokens": int(usage.get("output_tokens") or 0)}
    return {"text": r.get("text") or "", "model": r.get("model") or model_id, "cost_usd": r.get("cost_usd"),
            "usage": u, "stop_reason": stop, "billing": r.get("billing")}


def parse():
    from llm_playbook.backends.claude_sdk import parse_json_from_text
    return parse_json_from_text


def client():
    return call, parse()
