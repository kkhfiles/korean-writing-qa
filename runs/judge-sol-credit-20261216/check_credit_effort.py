"""판정기의 사다리 경로(`via_review`)가 크레딧 단계에서 어떤 모델과 사고 깊이로 부르는지 — 네트워크 없이 확인.

크레딧 호출 함수를 가짜로 바꿔 넘어온 값만 적는다(요금 없음 · 장부에 안 적음).

    python -X utf8 runs/judge-sol-credit-20261216/check_credit_effort.py
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import judge_layer2 as judge  # noqa: E402
from llm_playbook import credits, ladder  # noqa: E402

seen = []


def fake(name):
    def call(alias, system, user, timeout, effort, max_tokens, **kw):
        seen.append((name, alias, effort))
        return "[]", f"fake-{alias}", {"cost_usd": 0.0, "usage": {}, "billing": f"api:{name}"}
    return call


ladder.CREDIT_ADAPTERS = {k: fake(k) for k in ladder.CREDIT_ADAPTERS}
real_wants = credits.wants
for which, model, effort in (("codex", "sol-high", None), ("claude", "opus", "low"), ("claude", "sonnet", "medium")):
    seen.clear()
    direct = []

    def client(**kw):
        direct.append((kw.get("model"), kw.get("effort")))
        return {"text": "[]", "model": kw.get("model"), "usage": {}}
    call, _ = judge.via_review(which, (client, None))
    call(model=model, system="s", user="u", max_tokens=100, timeout=5, **({"effort": effort} if effort else {}))
    print(f"판정기가 부탁한 것 {which} {model} {effort or ''} → 크레딧 단계 {seen or '안 씀'} · 판정기 호출 함수 {direct or '안 부름'}")
