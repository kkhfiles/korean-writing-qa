"""측정 전용 판정기 입구 — `scripts/judge_layer2.py` 를 그대로 부르되 호출만 GPT 크레딧(`sol_credit`)으로 보낸다.

판정기의 Codex 경로와 같게 `--backend codex` 로 부른다(검사 단계 없이 한 모델 · 비용 한도 밖). 판정기 파일은 고치지 않는다.
인자는 판정기와 같다 — `--model sol-high` 처럼 별칭을 준다.

    python -X utf8 runs/judge-sol-credit-20261216/judge_sol.py <문서> --model sol-high --json out.json [--since main]
"""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "scripts"))
import sol_credit  # noqa: E402


def load_judge():
    spec = importlib.util.spec_from_file_location("judge_layer2", REPO / "scripts/judge_layer2.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["judge_layer2"] = mod
    spec.loader.exec_module(mod)
    return mod


def main(argv: list[str]) -> int:
    argv = list(argv)
    if "--backend" in argv:
        i = argv.index("--backend")
        del argv[i:i + 2]
    argv += ["--backend", "codex"]
    sol_credit.TAG["arm"] = os.environ.get("SOL_ARM") or "judge"
    judge = load_judge()
    try:
        return judge.main(argv, backend=sol_credit.client())
    except sol_credit.BudgetStop as e:
        print(f"⛔ 크레딧 예산에 닿아 멈춤 — {e}", flush=True)
        return 5


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
