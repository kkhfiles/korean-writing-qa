"""「긴 한 줄」과 「텍스트 이어쓰기 나열」 가독성 주의 규칙을 고정한다."""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import repo_paths  # noqa: E402

CHECKER = repo_paths.CHECKER

MD_HEAD = "---\nform: structured\n---\n\n# 검토 보고\n\n**검토 요약** — 항목별 결과\n\n"
HTML_HEAD = '<h1>검토 보고</h1>\n<p class="lede">검토 요약 — 항목별 결과</p>\n'


def load_checker():
    spec = importlib.util.spec_from_file_location("doc_style_check_layout", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LayoutReadabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not CHECKER.is_file():
            raise unittest.SkipTest(f"전역 검사기가 없습니다: {CHECKER}")
        cls.checker = load_checker()

    def scan(self, suffix: str, content: str, name: str = "doc") -> tuple[list[str], list[str]]:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / f"{name}{suffix}"
            p.write_text(content, encoding="utf-8")
            fn = self.checker.scan_md if suffix == ".md" else self.checker.scan_html
            errs, warns, _ = fn(str(p))
        return [k for k, _ in errs], [k for k, _ in warns]

    def test_long_line_catches_both_formats(self) -> None:
        long_val = (
            "에이전트 스킬과 모델 컨텍스트 프로토콜 서버의 테스트 방법은 단순한 최종 태스크 성공률과 정적 검사를 넘어 "
            "인과적 통제 실험과 회귀 검증과 변이 테스트와 의미론적 퍼징과 행동 드리프트 검증 체계로 급격히 확장되었습니다"
        )
        _, md_w = self.scan(".md", MD_HEAD + f"- **배경** — {long_val}\n")
        _, html_w = self.scan(".html", HTML_HEAD + f"<ul><li><b>배경</b> — {long_val}</li></ul>")
        self.assertIn("긴 한 줄", md_w)
        self.assertIn("긴 한 줄", html_w)

    def test_inline_list_catches_comma_trailing_and_middot(self) -> None:
        cases = [
            "- **평가 대상** — 정적 구조 검증, 프로토콜 계약 확인, 런타임 행위 평가, 동적 보안 감사\n",
            "- **지원 도구** — 정적 검사기, 계약 검증기, 퍼저 등 도입 완료\n",
            "- **지원 도구** — 정적 검사기, 계약 검증기, 퍼저 및 회귀 러너 지원\n",
            "- **적용 대상** — 설계·구현·시험·검증 일체\n",
        ]
        for body in cases:
            with self.subTest(body=body.strip()):
                _, md_w = self.scan(".md", MD_HEAD + body)
                self.assertIn("텍스트 이어쓰기 나열", md_w)
        html_body = "<ul><li><b>평가 대상</b> — 정적 구조 검증, 프로토콜 계약 확인, 런타임 행위 평가, 동적 보안 감사</li></ul>"
        _, html_w = self.scan(".html", HTML_HEAD + html_body)
        self.assertIn("텍스트 이어쓰기 나열", html_w)

    def test_clean_cases_stay_quiet(self) -> None:
        long_text = (
            "에이전트 스킬과 모델 컨텍스트 프로토콜 서버의 테스트 방법은 단순한 최종 태스크 성공률을 넘어 "
            "인과적 통제 실험과 회귀 검증과 변이 테스트와 의미론적 퍼징 체계로 급격히 확장되었습니다. "
            "여기에 정적 구조 검증, 프로토콜 계약 확인, 런타임 행위 평가, 동적 보안 감사까지 포함합니다."
        )
        # 1. form: prose / form: app 면제
        _, w_prose = self.scan(".md", f"---\nform: prose\n---\n\n# 백서\n\n{long_text}\n")
        self.assertNotIn("긴 한 줄", w_prose)
        self.assertNotIn("텍스트 이어쓰기 나열", w_prose)

        _, w_app = self.scan(
            ".html",
            f'<meta name="form" content="app"><h1>보드</h1><ul><li>{long_text}</li></ul>',
        )
        self.assertNotIn("긴 한 줄", w_app)
        self.assertNotIn("텍스트 이어쓰기 나열", w_app)

        # 2. 지시 파일 면제(CLAUDE.md)
        _, w_inst = self.scan(".md", MD_HEAD + f"- **규칙** — {long_text}\n", name="CLAUDE")
        self.assertNotIn("긴 한 줄", w_inst)
        self.assertNotIn("텍스트 이어쓰기 나열", w_inst)

        # 3. 긴 URL 링크, 긴 원문 인용, 마크다운 표, 수치 쉼표, 2항목 짝, 3항목 가운뎃점, 중첩 목록
        clean_md = MD_HEAD + "\n".join([
            "- **참고 문서** — [연동 안내서](https://example.com/very/long/path/that/exceeds/one/hundred/and/twenty/characters/if/counted/raw/url/strings)",
            "- **원문** — 「이 지침은 관련 배경을 모르는 독자가 읽어도 즉시 이해할 수 있도록 대상과 범위와 출처와 산식을 모두 풀어서 설명해야 하는 예외적인 원문 인용 구문입니다」",
            "| 항목 | 설명 | 비고 |",
            "|---|---|---|",
            "| 상세 표 | " + "가" * 130 + " | 정적 검사, 계약 확인, 행위 평가, 보안 감사 |",
            "- **예산** — 1,000, 2,000원 수준",
            "- **핵심 짝** — 정적 검사와 동적 검증 지원",
            "- **복합 영역** — 설계·구현·검증 단계 완료",
            "- **코드 목록** — `call(a, b, c, d)` 호출 확인",
        ]) + "\n"
        _, w_clean_md = self.scan(".md", clean_md)
        self.assertNotIn("긴 한 줄", w_clean_md)
        self.assertNotIn("텍스트 이어쓰기 나열", w_clean_md)

        # 4. 중첩 HTML <li> 에서 바깥 <li> 만 재는지 확인
        nested_html = HTML_HEAD + (
            "<ul><li><b>상위 분류</b> — 요약"
            "<ul><li>하위 항목 첫째 — 짧은 설명</li>"
            "<li>하위 항목 둘째 — 짧은 설명</li>"
            "<li>하위 항목 셋째 — 짧은 설명</li></ul>"
            "</li></ul>"
        )
        _, w_nested = self.scan(".html", nested_html)
        self.assertNotIn("긴 한 줄", w_nested)
        self.assertNotIn("텍스트 이어쓰기 나열", w_nested)


    def test_list_indent_flags_under_four_spaces_only(self) -> None:
        bad = {
            "2칸": "- **상위 항목** — 요약\n  - 하위 항목 첫째\n  - 하위 항목 둘째\n",
            "3칸 번호": "1. **상위 항목** — 요약\n   - 하위 항목 첫째\n",
            "깊은 2칸": "- **상위** — 요약\n    - 하위\n      - 더 하위\n",
        }
        for label, body in bad.items():
            with self.subTest(label=label):
                _, md_w = self.scan(".md", MD_HEAD + body)
                self.assertIn("목록 들여쓰기", md_w)
        good = {
            "4칸": "- **상위 항목** — 요약\n    - 하위 항목 첫째\n    - 하위 항목 둘째\n",
            "8칸 단계": "- **상위** — 요약\n    - 하위\n        - 더 하위\n    - 하위 둘째\n",
            "같은 단계": "- **첫째** — 요약\n- **둘째** — 요약\n",
            "펜스 안": "```\n- 가\n  - 나\n```\n",
            "HTML 주석 안": "<!--\n- 가\n  - 나\n-->\n",
        }
        for label, body in good.items():
            with self.subTest(label=label):
                _, md_w = self.scan(".md", MD_HEAD + body)
                self.assertNotIn("목록 들여쓰기", md_w)
        _, inst_w = self.scan(".md", MD_HEAD + bad["2칸"], name="CLAUDE")
        self.assertNotIn("목록 들여쓰기", inst_w)


if __name__ == "__main__":
    unittest.main()
