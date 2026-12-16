"""판정 호출은 사다리 `review` 한 칸으로 — 막히면 다른 모델로 넘기지 않고 바로 실패한다(2026-10-19).

**왜 있나.** 판정기는 점검표로 잰 모델이어야 그 값이 산다(`docs/calibration-20260929.md`). 그래서 엔진이
막혔을 때 다른 모델로 넘기면 안 되고, 그렇다고 막힌 엔진을 매번 두드려서도 안 된다. 사다리 `review` 는
폴백 없이 엔진 상태만 본다 — 막힌 엔진은 부르지 않고 「limited」로 바로 올리며, 한도로 실패하면 막힘을
적고, 답하면 지운다. 모델 이름과 부르는 길(탐침과 같은 클라이언트)은 그대로다.

모델은 부르지 않는다 — 클라이언트는 가짜이고 엔진 상태 함수는 바꿔 끼운다.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import judge_layer2 as judge  # noqa: E402

try:
    from llm_playbook import (credits as lp_credits, engine_state, ladder as lp_ladder,  # noqa: E402
                              models as lp_models)
    HAS_REVIEW = "review" in lp_models.ladders()
except Exception:  # noqa: BLE001 — 사다리가 없는 PC 에서는 이 시험을 건너뛴다
    HAS_REVIEW = False


class FakeClient:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def call(self, **kw):
        self.calls.append(kw)
        if self.error is not None:
            raise self.error
        return self.answer


@unittest.skipUnless(HAS_REVIEW, "llm_playbook 에 사다리 review 가 없음 — 감싸지 않는 길")
class JudgeReviewLadderTests(unittest.TestCase):
    def setUp(self):
        self.blocks, self.oks = [], []
        self.blocked = {}
        p = [patch.dict(os.environ, {"LLM_PLAYBOOK_EVENT_LOG": "off"}),
             patch.object(engine_state, "is_blocked", lambda e, now=None: e in self.blocked),
             patch.object(engine_state, "blocked", lambda e: self.blocked.get(e)),
             patch.object(engine_state, "record_block",
                          lambda e, kind, **kw: self.blocks.append((e, kind)) or None),
             # 크레딧 키가 있는 PC 에서는 구독이 막혀도 API 로 부른다(llm_playbook 2026-10-22) — 이 시험은
             # 「크레딧 없음」을 고정해 막힌 엔진을 안 부르는지 본다
             patch.object(lp_credits, "pick", lambda *a, **kw: None),
             patch.object(engine_state, "record_ok", lambda e: self.oks.append(e)),
             # GPT 5시간 통이 가득 — review 는 GPT 몫 남기기(reserve)를 안 받으므로 그래도 codex 를 부른다
             patch.object(engine_state, "util", lambda e: {"five_hour": 0.99, "at": __import__("time").time()})]
        for x in p:
            x.start()
            self.addCleanup(x.stop)

    def wrap(self, which, fake):
        call, parse = judge.via_review(which, (fake.call, "파서"))
        self.assertEqual(parse, "파서")
        return call

    def test_답하면_모델과_인자를_그대로_넘기고_막힘을_지운다(self):
        fake = FakeClient({"text": "[]", "model": "claude-opus-x", "cost_usd": 0.5, "usage": {"input_tokens": 3}})
        r = self.wrap("claude", fake)(model="opus", system="규칙", user="문서", max_tokens=12000,
                                       temperature=0, timeout=900)
        self.assertEqual(r, {"text": "[]", "model": "claude-opus-x", "cost_usd": 0.5,
                             "usage": {"input_tokens": 3}})
        self.assertEqual(fake.calls, [{"model": "opus", "system": "규칙", "user": "문서", "max_tokens": 12000,
                                       "timeout": 900, "temperature": 0}])
        self.assertEqual(self.oks, ["claude"])

    def test_멈춘_까닭과_과금_경로를_잘림_판정에_넘긴다(self):
        # 사다리는 둘을 버린다 — 안 넘기면 구독 경로의 끝까지 나온 긴 답도 잘림으로 보아 나눠 다시 부른다(2026-11-05)
        fake = FakeClient({"text": "[]", "model": "claude-opus-x", "cost_usd": 0.5, "usage": {"output_tokens": 21000},
                           "stop_reason": "end_turn", "billing": "subscription"})
        r = self.wrap("claude", fake)(model="opus", system="규칙", user="문서", max_tokens=12000, timeout=900)
        self.assertEqual(("end_turn", "subscription"), (r.get("stop_reason"), r.get("billing")))
        self.assertFalse(judge.truncated(r))

    def test_막힌_엔진은_부르지_않고_limited_로_바로_실패(self):
        self.blocked["claude"] = {"kind": "usage", "until": 1_900_000_000}
        fake = FakeClient({"text": "[]"})
        with self.assertRaisesRegex(RuntimeError, "claude limited"):
            self.wrap("claude", fake)(model="opus", system="s", user="u", timeout=10)
        self.assertEqual(fake.calls, [])

    def test_한도로_실패하면_막힘을_적고_실패(self):
        fake = FakeClient(error=RuntimeError("You've hit your weekly limit · resets 10am"))
        with self.assertRaisesRegex(RuntimeError, "limited"):
            self.wrap("claude", fake)(model="opus", system="s", user="u", timeout=10)
        self.assertEqual(self.blocks, [("claude", "usage")])
        self.assertEqual(len(fake.calls), 1)     # 다른 모델로 안 넘김 — 한 번만 불렀다

    def test_빈_답은_지적_0건이_아니라_실패(self):
        fake = FakeClient({"text": "  ", "model": "m"})
        with self.assertRaises(RuntimeError):
            self.wrap("claude", fake)(model="opus", system="s", user="u", timeout=10)

    def test_Codex_는_금액_없음(self):
        fake = FakeClient({"text": "[]", "model": "gpt-sol-high", "cost_usd": None, "usage": {}})
        r = self.wrap("codex", fake)(model="sol-high", system="s", user="u", timeout=10)
        self.assertIsNone(r["cost_usd"])
        self.assertEqual(fake.calls[0]["model"], "sol-high")
        self.assertEqual(self.oks, ["codex"])


    def test_사용량_보류는_실제로_부르는_모델의_칸으로_가른다(self):
        """(2026-10-20) 첫 등급 칸(astra)을 골라 sol-high 를 부르면서 GPT 5시간 사용률 보류로 막혔다."""
        fake = FakeClient({"text": "[]", "model": "gpt-astra", "cost_usd": None, "usage": {}})
        with self.assertRaisesRegex(RuntimeError, "codex"):
            self.wrap("codex", fake)(model="astra-medium", system="s", user="u", timeout=10)
        self.assertEqual(fake.calls, [], "보류할 모델(astra)인데 불렀습니다")

    def open_credits(self, answer=None, error=None):
        """크레딧이 열린 PC — 크레딧 호출 함수를 가짜로 바꾸고 무엇으로 불렀는지 적는다."""
        seen = []

        def fake(name):
            def call(alias, system, user, timeout, effort, max_tokens, **kw):
                seen.append((name, alias, max_tokens))
                if error is not None:
                    raise error
                return answer or "[]", "gpt-sol", {"cost_usd": 0.12, "usage": {"output_tokens": 5}, "billing": "api:시험"}
            return call
        for x in (patch.dict(lp_ladder.CREDIT_ADAPTERS, {"claude": fake("claude"), "codex": fake("codex")}),
                  patch.object(lp_credits, "wants", lambda *a, **kw: True),
                  patch.object(lp_credits, "expiring_only", lambda *a, **kw: False)):
            x.start()
            self.addCleanup(x.stop)
        return seen

    def test_크레딧이_열려도_Claude_판정은_구독으로_정한_깊이로(self):
        """(2026-12-16) 크레딧 단계가 판정기의 호출 함수를 건너뛰어, 깊이 지정 없이 API 크레딧으로 나갔다."""
        seen = self.open_credits()
        fake = FakeClient({"text": "[]", "model": "claude-opus-x", "usage": {}, "billing": "subscription"})
        r = self.wrap("claude", fake)(model="opus", effort="low", system="s", user="u", timeout=10)
        self.assertEqual(seen, [], "Claude 판정이 크레딧으로 나갔습니다")
        self.assertEqual([(c["model"], c["effort"]) for c in fake.calls], [("opus", "low")])
        self.assertEqual(r["billing"], "subscription")

    def test_Claude_구독이_막혀도_크레딧으로_넘기지_않는다(self):
        seen = self.open_credits()
        self.blocked["claude"] = {"kind": "usage", "until": 1_900_000_000}
        with self.assertRaisesRegex(RuntimeError, "claude limited"):
            self.wrap("claude", FakeClient({"text": "[]"}))(model="opus", system="s", user="u", timeout=10)
        self.assertEqual(seen, [])

    def test_GPT_판정은_크레딧으로_판정기가_정한_모델과_깊이로(self):
        """(2026-12-16) sol-high 를 부탁했는데 크레딧 단계가 등급 칸의 sol-medium 으로 불렀다."""
        seen = self.open_credits()
        fake = FakeClient({"text": "[]", "model": "gpt-sol", "usage": {}})
        r = self.wrap("codex", fake)(model=judge.CODEX_MODEL, system="s", user="u", max_tokens=12000, timeout=10)
        self.assertEqual(seen, [("codex", judge.CODEX_MODEL, 12000)])
        self.assertEqual(fake.calls, [], "크레딧이 답했는데 구독까지 불렀습니다")
        self.assertEqual((r["billing"], r["cost_usd"]), ("api:시험", 0.12))

    def test_GPT_크레딧이_끝나면_구독으로_같은_모델을_부른다(self):
        seen = self.open_credits(error=lp_credits.NoCredit("openai 쓸 키 없음"))
        fake = FakeClient({"text": "[]", "model": "gpt-sol", "cost_usd": None, "usage": {}})
        r = self.wrap("codex", fake)(model=judge.CODEX_MODEL, system="s", user="u", timeout=10)
        self.assertEqual(len(seen), 1)
        self.assertEqual([c["model"] for c in fake.calls], [judge.CODEX_MODEL])
        self.assertIsNone(r["cost_usd"])

    def test_판정기가_고른_클라이언트를_감싼다(self):
        client = (FakeClient({"text": "[]"}).call, "파서")
        with patch.object(judge.probe, "load_client", lambda which: client):
            got = judge.load_backend("claude")
        self.assertIsNot(got[0], client[0])
        self.assertEqual(got[1], "파서")

    def test_사다리_표에_review_가_없으면_감싸지_않는다(self):
        client = (lambda **kw: kw, "파서")
        with patch.object(lp_models, "ladders", lambda cfg=None: {}):
            self.assertIs(judge.via_review("claude", client), client)


class OldPlaybookTests(unittest.TestCase):
    def test_llm_playbook_이_없으면_감싸지_않는다(self):
        client = (lambda **kw: kw, "파서")
        with patch.dict(sys.modules, {"llm_playbook": None}):
            self.assertIs(judge.via_review("claude", client), client)


if __name__ == "__main__":
    unittest.main()
