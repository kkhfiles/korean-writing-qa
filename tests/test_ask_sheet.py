"""사람 확인 표 — 판정기가 넘긴 지적이 **사람이 하나씩 볼 수 있는 표**로 나가고, 적은 답이 바르게 돌아오는지 본다.

(2026-10-07 사용자 — 「최소한 md 파일에 표 형태로 정리라도 해줘야 사람이 하나씩 본 뒤에
판단할 것 아닌가」) 모델은 안 부른다.

**지키는 것**

- 한 줄이 한 행이고, 같은 줄의 지적 둘은 한 행에 모이나 — 답이 줄에 묶이므로
- 짚은 표현이 굵게 나오고 판정기 제안 · 넘긴 까닭 · 빈 답 칸이 있나
- 칸 안의 `|` 가 표를 깨지 않나
- `그대로`만 답 기록에 남나 — ⛔ `고침`을 답으로 적으면 고치기 전에 지적이 닫힌다
- 보류 · 빈칸은 열린 채 남나
- 넷 가운데 하나로 시작하지 않는 글은 닫지도 고칠 목록에 넣지도 않고 따로 돌려주나
- 표를 만든 뒤 바뀐 줄의 답은 거절하나 · 위에 줄이 늘어도 같은 글의 줄을 찾아가나
- 열쇠 주석이 없는 표는 거절하나 — 줄을 짐작해 답을 적지 않는다
"""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))

import ask_sheet  # noqa: E402
import judge_layer2 as judge  # noqa: E402
import layer2_coverage as coverage  # noqa: E402
from test_judge_layer2 import FakeBackend  # noqa: E402
from personal_settings_off import setUpModule, tearDownModule  # noqa: E402,F401

DOC = ("# 소개\n\n"
       "업무 목록은 매일 갱신됩니다.\n\n"
       "일주일이 지나면 작업 내용의 기억이 흐려집니다.\n\n"
       "마감이 가까운 업무를 맨 위에 표시합니다 | 표 기호가 든 줄.\n")
A1 = {"line": 5, "phrase": "기억이 흐려집니다", "category": "업무에서 쓰는 말로 쓰기",
      "fix": "정확히 기억하기 어렵습니다", "why": "문맥에 따라 정상일 수 있음", "decide": "ask"}
A2 = {"line": 5, "phrase": "일주일이 지나면", "category": "판단어의 기준 누락",
      "fix": "7일이 지나면", "why": "기간 기준이 불분명", "decide": "ask"}
A3 = {"line": 7, "phrase": "맨 위에 표시합니다", "category": "군더더기 지우기",
      "fix": "맨 위에 | 둡니다", "why": "시험", "decide": "ask"}


class _SheetBase(unittest.TestCase):

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.saved = judge.LOG, coverage.ANSWERS, coverage.DECISIONS
        judge.LOG = self.dir / "calls.jsonl"
        coverage.ANSWERS = self.dir / "answers.jsonl"
        coverage.DECISIONS = self.dir / "decisions.jsonl"
        self.doc = self.dir / "d.md"
        self.doc.write_text(DOC, encoding="utf-8")
        self.sheet = self.dir / "asks.md"
        rc, out = self.run_main([str(self.doc)], backend=FakeBackend([A1, A2, A3]).pair())
        self.assertEqual(0, rc, f"판정 단계가 실패해 시험할 사람 확인이 없습니다: {out[-300:]}")

    def tearDown(self) -> None:
        judge.LOG, coverage.ANSWERS, coverage.DECISIONS = self.saved
        self.tmp.cleanup()

    def run_main(self, argv, backend=None) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = judge.main(argv, backend=backend)
        return rc, out.getvalue()

    def make_sheet(self) -> str:
        rc, out = self.run_main([str(self.doc), "--sheet", str(self.sheet)])
        self.assertEqual(1, rc, out)
        return self.sheet.read_text(encoding="utf-8")

    def fill(self, answers: dict[str, str]) -> None:
        """사람이 하듯 답 칸(맨 오른쪽 빈칸)에 적는다."""
        rows = []
        for raw in self.sheet.read_text(encoding="utf-8").splitlines():
            for qid, ans in answers.items():
                if raw.startswith(f"| {qid.lstrip('Q')} |") and raw.endswith("|  |"):
                    raw = raw[:-len("|  |")] + f"| {ans} |"
            rows.append(raw)
        self.sheet.write_text("\n".join(rows), encoding="utf-8")

    def open_lines(self) -> list[int]:
        lines = coverage.read_doc(self.doc).splitlines()
        return sorted({n for n, _ in coverage.open_asks(coverage.doc_key(self.doc), lines, judge.LOG)})

    def kept_note(self) -> str:
        """「그대로」 답 기록의 까닭 — 「고침」 답대로 고친 글의 승인 기록은 뺀다."""
        rows = [json.loads(l) for l in coverage.ANSWERS.read_text(encoding="utf-8").splitlines()]
        return [r for r in rows if not r.get("approved")][-1]["note"]


class SheetTests(_SheetBase):

    def test_one_row_per_line(self) -> None:
        text = self.make_sheet()
        rows = [l for l in text.splitlines() if l[:4] in ("| 1 ", "| 2 ", "| 3 ")]
        self.assertEqual(2, len(rows), "같은 줄의 지적 둘이 한 행에 안 모였습니다 — 답은 줄에 묶입니다")
        self.assertIn("| # | 원문 | 고친 말 | 고친 이유 | 제 의견 | 답 |", text,
                      "판정 요청 표준 칸(2026-10-28 사용자가 정함)과 다릅니다")
        self.assertIn("원문을 고칠까요?", text)
        self.assertIn("**기억이 흐려집니다**", rows[0])
        self.assertIn("**일주일이 지나면**", rows[0])
        self.assertIn("7일이 지나면", rows[0])
        self.assertIn("기간 기준이 불분명", rows[0])

    def test_columns_hold_and_answer_cell_is_empty(self) -> None:
        keys, answers = ask_sheet.parse(self.make_sheet())
        self.assertEqual({"Q1", "Q2"}, set(keys))
        self.assertEqual({"Q1": "", "Q2": ""}, answers, "칸 안의 `|` 가 표를 깨 답 칸이 밀렸습니다")
        self.assertEqual(7, keys["Q2"]["line"])

    def test_keep_is_recorded_and_edit_is_not(self) -> None:
        self.make_sheet()
        self.fill({"Q1": "그대로 — 정해진 문구", "Q2": "고침"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(1, rc, out)
        self.assertEqual([7], self.open_lines(),
                         "「고침」을 답으로 적어 고치기 전에 지적이 닫혔거나 「그대로」가 안 적혔습니다")
        self.assertIn("고칠 것 1건", out)
        self.assertIn("맨 위에 표시합니다", out)
        note = self.kept_note()
        self.assertIn("그대로 — 정해진 문구", note, "사용자가 적은 답이 기록에 안 남았습니다")

    def test_free_text_is_neither_recorded_nor_listed_as_a_fix(self) -> None:
        # 2026-10-07 실제 답 — 「이건 그냥 놔두자」가 「고칠 것」 목록에 실렸다
        self.make_sheet()
        self.fill({"Q1": "이건 그냥 놔두자", "Q2": "고침"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(1, rc, out)
        self.assertEqual([5, 7], self.open_lines(), "글로 적은 답을 낱말로 짐작해 닫았습니다")
        self.assertIn("고칠 것 1건", out, "유지하라는 글이 고칠 목록에 섞였습니다")
        self.assertIn("글로 적은 답 1건", out)
        self.assertIn("이건 그냥 놔두자", out)

    def test_hold_and_blank_stay_open(self) -> None:
        self.make_sheet()
        self.fill({"Q1": "보류"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(1, rc, out)
        self.assertEqual([5, 7], self.open_lines())
        self.assertIn("보류 · 빈칸 2건", out)

    def test_all_kept_closes_everything(self) -> None:
        self.make_sheet()
        self.fill({"Q1": "그대로", "Q2": "그대로"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(0, rc, out)
        self.assertEqual([], self.open_lines())

    def test_changed_line_is_refused(self) -> None:
        self.make_sheet()
        self.doc.write_text(DOC.replace("일주일이 지나면", "열흘이 지나면"), encoding="utf-8")
        self.fill({"Q1": "그대로"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertIn("그 줄이 바뀌었습니다", out)
        self.assertFalse(coverage.ANSWERS.exists(), "사용자가 본 문장과 다른 줄에 답을 적었습니다")

    def test_shifted_line_is_followed(self) -> None:
        self.make_sheet()
        self.doc.write_text(DOC.replace("# 소개\n", "# 소개\n\n새로 넣은 첫 문단입니다.\n"), encoding="utf-8")
        self.fill({"Q1": "그대로"})
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual([9], self.open_lines(), "위에 줄이 늘자 같은 글의 줄을 못 찾았습니다")

    def test_a_sheet_without_keys_is_refused(self) -> None:
        text = self.make_sheet()
        self.sheet.write_text(text.split("<!--")[0], encoding="utf-8")
        rc, out = self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(2, rc, out)
        self.assertFalse(coverage.ANSWERS.exists())


class ScreenTests(_SheetBase):
    """(2026-10-13 사용자 「10개 이하일 경우에는 그냥 화면에서 보여줘도 될 듯」) 지적이 적으면
    대화로 묻고 답을 `--reply` 로 받는다 — 표는 줄 해시를 지키려고 그대로 만든다."""

    def test_few_asks_are_listed_on_screen_with_the_sheet_numbers(self) -> None:
        rc, out = self.run_main([str(self.doc), "--sheet", str(self.sheet)])
        self.assertEqual(1, rc, out)
        self.assertIn("화면으로 묻습니다", out)
        self.assertIn("| # | 원문 | 고친 말 | 고친 이유 | 제 의견 | 답 |", out, "대화에서도 표준 칸 표로 묻습니다")
        self.assertIn("| 1 | ", out)
        self.assertIn("| 2 | ", out)
        self.assertIn("**기억이 흐려집니다**", out)
        self.assertIn("7일이 지나면", out)
        self.assertIn("--reply", out)
        self.assertTrue(self.sheet.is_file(), "줄 해시를 지킬 표를 안 만들었습니다")

    def test_many_asks_go_to_the_file(self) -> None:
        saved = ask_sheet.SCREEN_MAX
        ask_sheet.SCREEN_MAX = 2
        try:
            rc, out = self.run_main([str(self.doc), "--sheet", str(self.sheet)])
        finally:
            ask_sheet.SCREEN_MAX = saved
        self.assertIn("검토 화면으로 묻습니다", out)
        self.assertIn("review_screen.py", out, "많은 지적을 검토 화면으로 띄우는 명령을 안내하지 않았습니다(2026-11-02 결정)")
        self.assertIn("--serve", out)
        self.assertNotIn("--answers-from", out, "검토 화면은 답을 판정 기록에 바로 남깁니다")
        self.assertNotIn("| 1 | ", out, "많은 지적을 대화에 풀었습니다 — 하나씩 볼 수 없습니다")

    def test_replies_work_like_the_sheet(self) -> None:
        self.make_sheet()
        rc, out = self.run_main(["--answers-from", str(self.sheet),
                                 "--reply", "Q1 그대로 — 정해진 문구", "--reply", "Q2 고침"])
        self.assertEqual(1, rc, out)
        self.assertEqual([7], self.open_lines(), "대화 답의 「그대로」가 안 닫혔거나 「고침」이 미리 닫혔습니다")
        self.assertIn("고칠 것 1건", out)
        note = self.kept_note()
        self.assertIn("그대로 — 정해진 문구", note)
        learned = [json.loads(l) for l in coverage.DECISIONS.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(learned and all("대화로 받음" in d["source"] for d in learned),
                        "대화 답이 다음 판정이 따를 기록에 안 남았습니다")

    def test_a_reply_needs_a_known_number(self) -> None:
        self.make_sheet()
        for reply in ("Q9 그대로", "그대로"):
            rc, out = self.run_main(["--answers-from", str(self.sheet), "--reply", reply])
            self.assertEqual(2, rc, f"「{reply}」 를 받았습니다 — 줄을 짐작해 답을 적습니다")
        self.assertEqual([5, 7], self.open_lines())

    def test_a_reply_on_a_changed_line_is_refused(self) -> None:
        self.make_sheet()
        self.doc.write_text(DOC.replace("기억이 흐려집니다", "기억이 희미해집니다"), encoding="utf-8")
        rc, out = self.run_main(["--answers-from", str(self.sheet), "--reply", "Q1 그대로"])
        self.assertIn("그 줄이 바뀌었습니다", out, "사용자가 본 문장과 다른 줄에 답을 적었습니다")


class LearningTests(_SheetBase):
    """(2026-10-07 사용자 — 「내 기본 답변을 기반으로 판단했으면 좋겠는데, 현재 AI가
    애스컬레이션한 항목이 너무 많다」) 표의 답이 다음 판정에 쓰이나."""

    def decisions(self) -> list[dict]:
        return judge.load_decisions()

    def rejudge(self, reply) -> str:
        rc, out = self.run_main([str(self.doc)], backend=FakeBackend(reply).pair())
        return out

    def test_every_answer_is_learned_without_closing(self) -> None:
        self.make_sheet()
        self.fill({"Q1": "고침", "Q2": "이건 그냥 놔두자"})
        self.run_main(["--answers-from", str(self.sheet)])
        got = {(d["phrase"], d["kind"]) for d in self.decisions()}
        self.assertEqual({("기억이 흐려집니다", "고침"), ("일주일이 지나면", "고침"),
                          ("맨 위에 표시합니다", "글")}, got)
        self.assertEqual([5, 7], self.open_lines(), "배우는 기록이 지적을 닫았습니다")
        self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual(3, len(self.decisions()), "같은 표를 두 번 읽자 답이 두 번 쌓였습니다")

    def test_hold_and_blank_are_not_learned(self) -> None:
        self.make_sheet()
        self.fill({"Q1": "보류"})
        self.run_main(["--answers-from", str(self.sheet)])
        self.assertEqual([], self.decisions())

    def _seed(self, kinds: list[str], category: str = "업무에서 쓰는 말로 쓰기") -> None:
        coverage.DECISIONS.write_text("".join(
            json.dumps({"category": category, "phrase": f"p{i}", "fix": "f", "answer": k, "kind": k},
                       ensure_ascii=False) + "\n" for i, k in enumerate(kinds)), encoding="utf-8")

    def test_many_edits_in_a_category_do_not_turn_an_ask_into_a_fix(self) -> None:
        # 2026-10-12 고리 재현 시험 — 갈래별 고침 횟수로 바뀐 5건이 모두 문서만으로 못 가르는
        # 사실이었다. 고침 답은 낱말을 고친 것이라 사실 확인의 근거가 못 된다.
        self._seed(["고침"] * 9)
        out = self.rejudge([dict(A1, line=5)])
        self.assertIn("사람 확인 —", out, "고침 답이 많다고 판정기가 넘긴 사람 확인을 고칠 지적으로 바꿨습니다")
        self.assertEqual([5, 7], self.open_lines())

    def test_prompt_says_edit_answers_are_not_evidence_for_facts(self) -> None:
        self._seed(["고침"] * 3)
        fake = FakeBackend([])
        self.run_main([str(self.doc)], backend=fake.pair())
        self.assertIn("사실은 갈래가 같아도 이 답을 근거로 삼지 않는다", fake.calls[-1]["system"])

    def test_prompt_carries_the_users_own_words(self) -> None:
        self.make_sheet()
        self.fill({"Q2": "이건 그냥 놔두자"})
        self.run_main(["--answers-from", str(self.sheet)])
        fake = FakeBackend([])
        self.run_main([str(self.doc)], backend=fake.pair())
        system = fake.calls[-1]["system"]
        self.assertIn("## 사용자가 이미 답한 것", system)
        self.assertIn("이건 그냥 놔두자", system)
        self.assertIn("군더더기 지우기 — 글 1", system)


class ShortAnswerTests(_SheetBase):
    """(2026-10-28 사용자가 정한 판정 요청 형식) 「제 의견」 칸이 있고, 「전부 의견대로」처럼 짧게 답해도 된다.
    ⛔ 의견이 빈 행에 의견대로를 쓰면 거절한다 — 그 행의 답을 지어 넣지 않는다."""

    OPS = {"Q1": "그대로(정해진 문구)", "Q2": "고침"}

    def set_opinions(self, ops: dict[str, str]) -> None:
        rows = []
        for raw in self.sheet.read_text(encoding="utf-8").splitlines():
            for qid, op in ops.items():
                if raw.startswith(f"| {qid.lstrip('Q')} |") and raw.endswith("|  |  |"):
                    raw = raw[:-len("|  |  |")] + f"| {op} |  |"
            rows.append(raw)
        self.sheet.write_text("\n".join(rows), encoding="utf-8")

    def test_opinion_cell_is_read(self) -> None:
        self.make_sheet()
        self.set_opinions(self.OPS)
        self.assertEqual(self.OPS, ask_sheet.opinions(self.sheet.read_text(encoding="utf-8")))

    def test_all_as_opinion(self) -> None:
        self.make_sheet()
        self.set_opinions(self.OPS)
        rc, out = self.run_main(["--answers-from", str(self.sheet), "--reply", "전부 의견대로"])
        self.assertEqual(1, rc, out)
        self.assertEqual([7], self.open_lines(), "의견 「그대로」가 안 닫혔거나 의견 「고침」이 미리 닫혔습니다")
        self.assertIn("(의견대로)", self.kept_note(), "의견으로 채운 답과 사용자가 적은 답이 기록에서 안 갈립니다")

    def test_as_opinion_with_exceptions(self) -> None:
        got = ask_sheet.parse_replies(["의견대로, 단 2 그대로, 1 직접: 2개 표 중 한 행만"], self.OPS)
        self.assertEqual({"Q1": "직접: 2개 표 중 한 행만", "Q2": "그대로"}, got,
                         "「직접:」 글 안의 숫자에서 답을 잘랐거나 예외가 의견을 못 덮었습니다")

    def test_grouped_and_listed_lines(self) -> None:
        got = ask_sheet.parse_replies(["고침 1, 2\n아직 안 고름 3\n4 그대로 — 이름, 5 보류"])
        self.assertEqual({"Q1": "고침", "Q2": "고침", "Q4": "그대로 — 이름", "Q5": "보류"}, got)

    def test_a_blank_opinion_answered_by_number_is_accepted(self) -> None:
        # 2026-10-29 재검토 — 의견이 빈 2번을 직접 정했는데도 「의견대로」 전체를 거절했다
        ops = {"Q1": "고침", "Q2": ""}
        self.assertEqual({"Q1": "고침 (의견대로)", "Q2": "그대로"},
                         ask_sheet.parse_replies(["의견대로, 단 2 그대로"], ops))

    def test_a_numbered_answer_wins_whatever_the_line_order(self) -> None:
        got = ask_sheet.parse_replies(["1 그대로", "전부 의견대로"], {"Q1": "고침", "Q2": "고침"})
        self.assertEqual("그대로", got["Q1"], "앞줄에 번호로 적은 답을 뒷줄 「의견대로」가 덮었습니다")

    def test_natural_number_forms(self) -> None:
        self.assertEqual({"Q2": "그대로", "Q3": "고침", "Q4": "고침"},
                         ask_sheet.parse_replies(["2번 그대로", "고침 3번, q4"]))

    def test_old_reply_form_still_works(self) -> None:
        self.assertEqual({"Q1": "이건 그냥 놔두자"}, ask_sheet.parse_replies(["Q1 이건 그냥 놔두자"]))

    def test_trailing_punctuation_is_tolerated(self) -> None:
        """(2026-11-03 실사용) 「전부 의견대로.」를 끝의 마침표 하나 때문에 알아들을 수 없는 답으로 거절했다 —
        마침표를 빼고 다시 넘겨야 받았다."""
        want = ask_sheet.parse_replies(["전부 의견대로"], self.OPS)
        for reply in ("전부 의견대로.", "전부 의견대로. ", "의견대로!", "전부 의견대로。"):
            self.assertEqual(want, ask_sheet.parse_replies([reply], self.OPS), f"「{reply}」를 거절했습니다")
        self.assertEqual({"Q1": "고침", "Q2": "고침"}, ask_sheet.parse_replies(["고침 1, 2."]))

    def test_a_numbered_free_answer_is_kept_verbatim(self) -> None:
        """(2026-11-03 실사용) 「3. … 완료.」처럼 번호 뒤에 글로 답하자 답 전체를 거절했고, 세션이 표에
        「직접: …」로 바꿔 적어 넘겼다 — 사람 말을 세션이 고쳐 적은 것이다. 번호 뒤 글은 원문 그대로
        「글로 적은 답」으로 남기고, 고칠지 둘지는 세션이 원문을 읽고 가른다."""
        for reply in ("2. 시험 결과를 확인하고 끝냈습니다.", "2) 시험 결과를 확인하고 끝냈습니다.",
                      "2번 시험 결과를 확인하고 끝냈습니다.", "2: 시험 결과를 확인하고 끝냈습니다."):
            got = ask_sheet.parse_replies([reply])
            self.assertEqual({"Q2": "시험 결과를 확인하고 끝냈습니다."}, got, f"「{reply}」")
            self.assertEqual(ask_sheet.FREE, ask_sheet.kind_of(got["Q2"]), "글로 적은 답을 결정으로 바꿨습니다")

    def test_a_bare_answer_fits_a_one_item_sheet(self) -> None:
        """(2026-11-03 실사용) 묻는 것이 하나인 표에 「그대로」로 답했는데 번호가 없다고 거절했다."""
        self.assertEqual({"Q1": "그대로"}, ask_sheet.parse_replies(["그대로."], {"Q1": "고침"}))
        with self.assertRaises(ValueError):          # 둘 이상이면 어느 번호인지 짐작하지 않는다
            ask_sheet.parse_replies(["그대로"], {"Q1": "고침", "Q2": "그대로"})

    def test_ordinal_is_not_read_as_a_numbered_answer(self) -> None:
        """「3번째 …」를 3번의 글로 적은 답(「째 …」)으로 남기던 것(2026-11-03 검토) — 알아들을 수 없는 답으로 거절한다."""
        with self.assertRaises(ValueError):
            ask_sheet.parse_replies(["3번째 항목은 나중에 볼게요"])

    def test_a_numbered_free_answer_with_another_answer_on_the_line_is_refused(self) -> None:
        """글 안에서 「1 그대로」를 잘라 결정으로 읽으면 사람 말을 짐작한 것이다 — 한 줄에 하나씩 다시 받는다."""
        with self.assertRaises(ValueError):
            ask_sheet.parse_replies(["2. 시험 결과를 확인했습니다, 1 그대로"])

    def test_a_numbered_free_reply_is_surfaced_not_closed(self) -> None:
        self.make_sheet()
        rc, out = self.run_main(["--answers-from", str(self.sheet), "--reply", "2. 시험 결과를 확인하고 끝냈습니다."])
        self.assertEqual(1, rc, out)
        self.assertIn("글로 적은 답 1건", out)
        self.assertIn("시험 결과를 확인하고 끝냈습니다.", out)
        self.assertEqual([5, 7], self.open_lines(), "글로 적은 답으로 사람 확인을 닫았습니다")

    def test_as_opinion_on_a_blank_opinion_is_refused(self) -> None:
        self.make_sheet()
        self.set_opinions({"Q1": "그대로"})
        rc, out = self.run_main(["--answers-from", str(self.sheet), "--reply", "전부 의견대로"])
        self.assertEqual(2, rc, out)
        self.assertIn("「제 의견」 칸이 비어 의견대로로 답할 수 없는 번호 — 2", out)
        self.assertEqual([5, 7], self.open_lines(), "의견이 빈 행의 답을 지어 넣었습니다")

    def test_as_opinion_in_the_answer_cell(self) -> None:
        self.make_sheet()
        self.set_opinions(self.OPS)
        self.fill({"Q1": "의견대로"})
        _, answers = ask_sheet.parse(self.sheet.read_text(encoding="utf-8"))
        self.assertEqual("그대로(정해진 문구) (의견대로)", answers["Q1"])

    def test_legacy_seven_column_sheet_is_read(self) -> None:
        text = self.make_sheet()
        old = text.replace("| # | 원문 | 고친 말 | 고친 이유 | 제 의견 | 답 |",
                           "| 번호 | 줄 | 문장 | 갈래 | 판정기 제안 | 넘긴 까닭 | 답 |")
        old = old.replace("| 1 | ", "| Q1 | 5 | ", 1)
        keys, answers = ask_sheet.parse(old)
        self.assertIn("Q1", answers, "2026-10-29 전에 만든 표의 답을 못 읽습니다")


class KindTests(unittest.TestCase):

    def test_kinds(self) -> None:
        for raw, want in (("", ask_sheet.BLANK), ("보류", ask_sheet.HOLD), ("`그대로`", ask_sheet.KEEP),
                          ("그대로 — 이름", ask_sheet.KEEP), ("고침", ask_sheet.EDIT),
                          ("직접: 정확히 기억하기 어렵습니다", ask_sheet.EDIT),
                          ("고침, 인데 회기라는 말이 틀렸다", ask_sheet.EDIT),
                          ("삭제", ask_sheet.FREE), ("이건 그냥 놔두자", ask_sheet.FREE),
                          ("놔두지 말고 고치자", ask_sheet.FREE)):
            self.assertEqual(want, ask_sheet.kind_of(raw), raw)


if __name__ == "__main__":
    unittest.main()
