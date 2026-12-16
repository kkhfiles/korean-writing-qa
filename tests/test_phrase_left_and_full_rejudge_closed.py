"""고친 말 안에 남은 부분 문자열과 문서 전체 재판정의 닫은 지적 — 모델은 안 부른다.

(2026-12-15 대외 백서 검토) 판정기 동작 결함 둘을 그때 모양 그대로 재현한다.

- **짚은 표현이 고친 말 안에 부분 문자열로 남음** — 「택하든」을 「선택하든」으로 고친 뒤에도 「택하든」이
  줄에 글자로 남아 같은 지적이 두 번 다시 열렸다. 짚을 때 어절 첫머리였던 표현은 지금도 어절 첫머리에 있어야
  남은 것으로 본다. 짚을 때 어절 가운데였던 표현과 원래 줄을 모르는 옛 기록은 전처럼 글자로 대조한다(미탐 쪽을
  막는다).
- **문서 전체 재판정이 닫기 기록을 안 읽음** — 줄 단위 재판정(`--since`)은 닫은 지적을 판정기 입력에 넣는데,
  이미 판정한 문서를 `--since` 없이 다시 부르면 넣지 않아 앞서 닫은 지적을 다시 짚었다(지적 37건 중 28건이 앞서
  닫은 기록이 있는 줄).
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))

import judge_layer2 as judge  # noqa: E402
import layer2_coverage as coverage  # noqa: E402
from test_judge_layer2 import FakeBackend  # noqa: E402

BEFORE = "두 도구 가운데 어느 쪽을 택하든 결과 보고서의 형식은 같습니다. 보고서는 매주 갱신합니다."
# 「택하든」을 「선택하든」으로 고치면서 같은 줄의 다른 말도 고침(그때처럼 줄 해시도 바뀜)
AFTER = "두 도구 가운데 어느 쪽을 선택하든 결과 보고서의 양식은 같습니다. 보고서는 매주 갱신합니다."
# 같은 줄의 다른 말만 고치고 짚은 낱말은 그대로 둠
KEPT = "두 도구 가운데 어느 쪽을 택하든 결과 보고서의 양식은 같습니다. 보고서는 매주 갱신합니다."
DOC = ["# 소개", "", BEFORE, "", "마감이 가까운 업무를 맨 위에 둡니다."]
FIX = {"line": 3, "phrase": "택하든", "category": "입말 동사", "fix": "고르든", "why": "시험", "decide": "fix"}
ASK = dict(FIX, decide="ask")
NOTE = "이 문서는 작성자 원문 표현을 그대로 두기로 정한 검토 범위입니다"


class _Base(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.saved = judge.LOG, coverage.ANSWERS, coverage.DECISIONS, coverage.DISMISSALS
        judge.LOG = self.dir / "calls.jsonl"
        coverage.ANSWERS = self.dir / "answers.jsonl"
        coverage.DECISIONS = self.dir / "decisions.jsonl"
        coverage.DISMISSALS = self.dir / "dismissals.jsonl"
        self.doc = self.dir / "d.md"
        self.write(BEFORE)

    def tearDown(self) -> None:
        judge.LOG, coverage.ANSWERS, coverage.DECISIONS, coverage.DISMISSALS = self.saved
        self.tmp.cleanup()

    def write(self, line3: str) -> None:
        lines = list(DOC)
        lines[2] = line3
        self.doc.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def judge_with(self, item: dict) -> FakeBackend:
        fake = FakeBackend([item])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = judge.main([str(self.doc)], backend=fake.pair())
        self.assertEqual(0, rc, out.getvalue()[-300:])
        return fake

    def lines(self) -> list[str]:
        return coverage.read_doc(self.doc).splitlines()

    def open_fixes(self) -> list[int]:
        return sorted({n for n, _ in coverage.open_fixes(coverage.doc_key(self.doc), self.lines(), judge.LOG)})

    def open_asks(self) -> list[int]:
        return sorted({n for n, _ in coverage.open_asks(coverage.doc_key(self.doc), self.lines(), judge.LOG)})


class PhraseInsideAnotherWordTests(_Base):
    """결함 1 — 「택하든」 → 「선택하든」."""

    def test_a_dismissed_fix_stays_closed_after_rewriting_into_a_longer_word(self) -> None:
        self.judge_with(FIX)
        judge.dismiss(self.doc, 3, "대상아님", NOTE)
        self.write(AFTER)
        self.assertEqual([], self.open_fixes(), "「선택하든」 안의 「택하든」으로 닫은 지적이 다시 열렸습니다")

    def test_a_fix_closes_when_the_word_is_replaced_by_a_longer_word(self) -> None:
        self.judge_with(FIX)
        self.write(AFTER)
        self.assertEqual([], self.open_fixes(), "「택하든」을 고쳤는데 「선택하든」 안의 글자로 지적이 남았습니다")

    def test_an_ask_closes_when_the_word_is_replaced_by_a_longer_word(self) -> None:
        self.judge_with(ASK)
        self.write(AFTER)
        self.assertEqual([], self.open_asks(), "「택하든」을 고쳤는데 「선택하든」 안의 글자로 다시 물었습니다")

    def test_the_fix_reopens_when_the_word_itself_is_kept(self) -> None:
        # 대조군 — 짚은 낱말이 어절로 그대로 남았으면 열린다(문장도 바뀌어 닫은 근거가 달라졌을 수 있다)
        self.judge_with(FIX)
        judge.dismiss(self.doc, 3, "대상아님", NOTE)
        self.write(KEPT)
        self.assertEqual([3], self.open_fixes(), "짚은 낱말이 그대로 남았는데 지적이 닫혔습니다")

    def test_the_ask_stays_open_when_the_word_itself_is_kept(self) -> None:
        self.judge_with(ASK)
        self.write(KEPT)
        self.assertEqual([3], self.open_asks(), "짚은 낱말이 그대로 남았는데 묻지 않았습니다")

    def test_a_phrase_quoted_from_inside_a_word_still_matches_by_letters(self) -> None:
        # 대조군 — 짚을 때부터 어절 가운데였던 표현(「하든」)은 전처럼 글자로 대조한다
        self.judge_with(dict(FIX, phrase="하든", fix="해도"))
        self.write(AFTER)
        self.assertEqual([3], self.open_fixes(), "어절 가운데에서 짚은 표현을 어절 경계로 대조해 놓쳤습니다")

    def test_phrase_left_without_origin_matches_by_letters(self) -> None:
        # 원래 줄을 모르는 옛 기록 — 전처럼 글자로 대조한다
        self.assertTrue(coverage.phrase_left("택하든", AFTER))
        self.assertFalse(coverage.phrase_left("택하든", AFTER, BEFORE))
        self.assertTrue(coverage.phrase_left("택하든", KEPT, BEFORE))
        self.assertTrue(coverage.phrase_left("택하든", "어느 쪽을 **택하든** 같습니다", BEFORE))

    def test_kept_flagged_ignores_the_phrase_inside_a_longer_word(self) -> None:
        # 줄 단위 재판정의 「고친 줄에 남은 표현」 — 같은 부분 문자열 대조였다
        root = dict(FIX, line_key=coverage.line_key(BEFORE), text=BEFORE)
        info = {3: {"round": 1, "root": BEFORE, "root_found": [root]}}
        lines = list(DOC)
        lines[2] = AFTER
        self.assertEqual([], judge.kept_flagged(lines, [3], info, [], []),
                         "「선택하든」 안의 「택하든」을 고친 줄에 남은 표현으로 붙였습니다")
        lines[2] = KEPT
        self.assertEqual(1, len(judge.kept_flagged(lines, [3], info, [], [])),
                         "고친 줄에 「택하든」이 그대로 남았는데 붙이지 않았습니다")

    def test_joining_the_previous_word_is_not_a_fix(self) -> None:
        # 대조군 — 앞말과 붙여 쓰기만 했으면 표현은 남은 것이다(「검토 결과를」 → 「검토결과를」)
        self.assertTrue(coverage.phrase_left("결과를 낸다", "이번 검토결과를 낸다", "이번 검토 결과를 낸다"))
        self.assertFalse(coverage.phrase_left("결과를 낸다", "이번 시험결과를 낸다", "이번 검토 결과를 낸다"))

    def test_kept_flagged_when_the_fix_only_contains_the_letters(self) -> None:
        # 수정안이 「선택하든」인데 줄에는 「택하든」이 그대로 — 수정안이 그 표현을 품은 것이 아니다
        root = dict(FIX, fix="선택하든", line_key=coverage.line_key(BEFORE), text=BEFORE)
        info = {3: {"round": 1, "root": BEFORE, "root_found": [root]}}
        lines = list(DOC)
        lines[2] = KEPT
        self.assertEqual(1, len(judge.kept_flagged(lines, [3], info, [], [])),
                         "수정안 「선택하든」에 글자로 든다고 남은 「택하든」을 놓쳤습니다")
        root["fix"] = "택하든 간에"       # 덧붙이기만 한 수정안은 표현이 남는 것이 맞다
        self.assertEqual([], judge.kept_flagged(lines, [3], info, [], []))

    def test_kept_flagged_with_word_frequency(self) -> None:
        # 실제 판정은 드문 어간 빈도를 함께 넘긴다 — 글자 대조에서 빠진 뒤 어간 대조로 다시 붙지 않아야 한다
        root = dict(FIX, line_key=coverage.line_key(BEFORE), text=BEFORE)
        info = {3: {"round": 1, "root": BEFORE, "root_found": [root]}}
        lines = list(DOC)
        lines[2] = AFTER
        self.assertEqual([], judge.kept_flagged(lines, [3], info, [], [], judge.load_freq()))

    def test_a_longer_word_does_not_revive_the_phrase(self) -> None:
        info = {"root_found": [dict(FIX, text=BEFORE)]}
        self.assertIsNone(judge.revived({"phrase": "고르든", "fix": "선택하든"}, info))
        self.assertEqual("택하든", judge.revived({"phrase": "고르든", "fix": "택하든"}, info))

    def test_why_does_not_call_a_rewritten_word_unfixed(self) -> None:
        for item in (FIX, ASK):
            with self.subTest(decide=item["decide"]):
                self.write(BEFORE)
                self.judge_with(item)
                self.write(AFTER)
                got = [e for e in judge.why_changed(self.doc) if e["phrase"] == "택하든"]
                self.assertEqual({(3, "다르게 고침")}, {(e["line"], e["status"]) for e in got})


class FullRejudgeReadsClosedTests(_Base):
    """결함 2 — 닫기 기록이 있는 문서를 `--since` 없이 다시 판정함."""

    @staticmethod
    def users(fake: FakeBackend) -> list[str]:
        # 줄마다 내는 판정 — 글 단위 일관성 질문은 시스템 프롬프트가 따로다
        return [c["user"] for c in fake.calls if c.get("system") != judge.CONSISTENCY_SYSTEM]

    def test_full_rejudge_sends_dismissed_findings(self) -> None:
        self.judge_with(FIX)
        judge.dismiss(self.doc, 3, "대상아님", NOTE)
        fake = self.judge_with(FIX)
        users = self.users(fake)
        self.assertTrue(users)
        self.assertTrue(all("- 3행 「택하든」" in u for u in users),
                        "문서 전체 재판정이 앞서 닫은 지적을 판정기 입력에 넣지 않았습니다")

    def test_full_rejudge_leaves_out_the_reason_and_limits_the_scope(self) -> None:
        # 닫은 까닭까지 실으면 닫은 적 없는 줄의 결함도 덜 짚었다(2026-12-17 측정)
        self.judge_with(FIX)
        judge.dismiss(self.doc, 3, "대상아님", NOTE)
        users = self.users(self.judge_with(FIX))
        self.assertTrue(users)
        self.assertTrue(all(NOTE not in u and judge.FULL_CLOSED_HEAD in u for u in users))

    def test_line_rejudge_still_sends_the_reason(self) -> None:
        # 줄 단위 재판정은 그 줄만 보므로 까닭까지 싣는다 — 2026-12-17 에 바꾸지 않은 길
        got = judge.closed_lines([(3, {"phrase": "택하든", "reason": "대상아님", "note": NOTE})])
        self.assertIn(NOTE, " ".join(got))

    def test_note_lists_each_phrase_once_and_cuts_long_ones(self) -> None:
        long = "가" * (judge.FULL_CLOSED_PHRASE + 20)
        rows = [(3, {"phrase": "택하든"}), (3, {"phrase": "택하든"}), (3, {"phrase": long}),
                (4, {"phrase": " "}), (9, {"phrase": "밖"})]
        got = judge.full_closed_note({"label": "1-5"}, rows).splitlines()[-1]
        self.assertEqual("- 3행 「택하든」, 「" + long[:judge.FULL_CLOSED_PHRASE] + "…」", got)
        self.assertEqual("", judge.full_closed_note({"label": "1-5"}, rows[3:]))

    def test_full_rejudge_sends_closed_findings_of_an_edited_line(self) -> None:
        # 닫은 뒤 그 줄의 다른 말을 고친 경우 — 줄 단위 재판정과 같이 글자가 절반 넘게 같은 줄에 싣는다
        self.judge_with(FIX)
        judge.dismiss(self.doc, 3, "대상아님", NOTE)
        self.write(KEPT)
        fake = self.judge_with(FIX)
        self.assertTrue(all("- 3행 「택하든」" in u for u in self.users(fake)))

    def test_first_judgment_input_is_unchanged(self) -> None:
        # 닫은 기록이 없으면 입력은 탐침과 같다(잰 것과 도는 것이 같아야 한다)
        fake = self.judge_with(FIX)
        self.assertTrue(all("닫은 지적" not in u for u in self.users(fake)))


if __name__ == "__main__":
    unittest.main()
