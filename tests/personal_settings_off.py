"""시험 도우미 — 이 PC 의 개인 설정과 명령줄 기본값을 이 시험 모듈에서만 끈다.

시험 모듈에 아래 한 줄을 두면 `unittest` 가 그 모듈의 앞뒤에서 부른다.

    from personal_settings_off import setUpModule, tearDownModule  # noqa: E402,F401

**왜 실행기가 아니라 시험 모듈에 있나** (2026-12-17) — 전에는 `scripts/run_tests.py` 만 이 값을 넣었다. 그래서 같은
커밋이 실행기로는 통과하고 `python -m unittest` 로는 47건 실패했다(README 와 CONTRIBUTING 이 안내하는 명령이 뒤엣것).
실행기가 모든 시험의 설정을 가려, 그 설정에서만 나는 코드 결함도 안 보였다(`bench_loop.py` 의 0회차 재사용).

⛔ 필요한 모듈에만 둔다 — 모든 모듈에 두면 설정을 켠 사람에게만 나는 결함을 다시 가린다. 새로 새는 시험은 CI 의
「개인 설정을 켠 시험」이 잡는다. 다만 Claude 설치나 설정 저장소가 있어야 도는 시험은 CI 에서 건너뛰므로 못 잡는다 —
그런 시험은 설치된 PC 의 기본 checkout 에서 전체 시험을 돌려야 보인다.
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest import mock

#: 개인 목록(`check_scope` · `check_level` · `budget_scale`)은 없는 파일로 — 훅과 판정기가 모두 이 변수를 먼저 본다.
#: 글 단위 일관성 질문은 명령줄 판정에 호출을 하나 더한다 — 줄마다 내는 판정의 호출 수와 프롬프트를 보는 시험은 끄고,
#: 그 질문 자체는 `test_consistency_pass` 와 `test_bench_loop` 의 일관성 시험이 켜고 본다.
SETTINGS = {"KOREAN_QA_PUBLISH_REPOS": str(Path(__file__).resolve().parent / "no-personal-list.toml"),
            "KOREAN_QA_CONSISTENCY": "off"}
CLEARED = ("KOREAN_QA_LEVEL", "KOREAN_QA_JUDGE_THINKING")

_active: list = []


def setUpModule() -> None:
    patch = mock.patch.dict(os.environ, SETTINGS)
    patch.start()
    _active.append(patch)
    for name in CLEARED:
        os.environ.pop(name, None)


def tearDownModule() -> None:
    _active.pop().stop()      # `patch.dict` 는 지운 변수까지 시작 전으로 돌려놓는다
