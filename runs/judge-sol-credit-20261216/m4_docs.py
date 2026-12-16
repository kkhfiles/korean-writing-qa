"""M4 — 실제 문서 두 편(보통, 큰)을 처음부터 판정해 한 번의 첫 판정 비용과 시간을 잰다.

이미 공개된 이 저장소 문서만 쓴다(밖으로 나가는 글이라). 판정 기록은 실행 폴더에 격리해 실사용 기록과 섞이지 않게 한다.

    env -u ANTHROPIC_API_KEY python -X utf8 runs/judge-sol-credit-20261216/m4_docs.py balanced
    python -X utf8 runs/judge-sol-credit-20261216/m4_docs.py sol-high
    python -X utf8 runs/judge-sol-credit-20261216/m4_docs.py show
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import sol_credit  # noqa: E402

OUT = sol_credit.DATA / "m4"
DOCS = {"보통": "docs/user-feedback-workflow.md", "큰": "README.md"}


def rows_of(folder: Path) -> list[dict]:
    log = folder / "judge.jsonl"
    return [json.loads(x) for x in log.open(encoding="utf-8") if x.strip()] if log.exists() else []


def run(arm: str) -> int:
    for size, rel in DOCS.items():
        folder = OUT / f"{arm}-{size}"
        if rows_of(folder):
            continue
        if arm != "balanced" and not sol_credit.spent_today()["ok"]:
            print("⛔ 크레딧 오늘 예산 넘음 — 멈춤")
            return 5
        folder.mkdir(parents=True, exist_ok=True)
        doc = folder / Path(rel).name
        doc.write_text((REPO / rel).read_text(encoding="utf-8"), encoding="utf-8")
        env = dict(os.environ, SOL_ARM=f"m4:{arm}:{size}")
        for k, f in (("JUDGE", "judge"), ("ANSWER", "answers"), ("DECISION", "decisions"), ("DISMISS", "dismissals"),
                     ("INSTRUCTION", "instructions")):
            env[f"KOREAN_QA_{k}_LOG"] = str(folder / f"{f}.jsonl")
        tool = ([str(REPO / "scripts/judge_layer2.py"), str(doc), "--backend", "claude", "--level", "balanced"]
                if arm == "balanced" else [str(HERE / "judge_sol.py"), str(doc), "--model", arm])
        t = time.time()
        r = subprocess.run([sys.executable, "-X", "utf8", *tool, "--internal", "--json", str(folder / "out.json")],
                           capture_output=True, text=True, encoding="utf-8", env=env)
        (folder / "meta.json").write_text(json.dumps({"rc": r.returncode, "sec": round(time.time() - t, 1),
                                                      "tail": (r.stdout + r.stderr)[-1500:]}, ensure_ascii=False), encoding="utf-8")
        print(arm, size, "rc", r.returncode, f"{time.time() - t:.0f}초", flush=True)
    return 0


def show() -> None:
    for folder in sorted(OUT.glob("*-*")):
        rows = rows_of(folder)
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        doc = next(folder.glob("*.md"))
        print(f"{folder.name} · {len(doc.read_text(encoding='utf-8'))}자 · 호출 {len(rows)} · 실패 "
              f"{sum(not r.get('ok') for r in rows)} · 지적 {sum(r.get('findings') or 0 for r in rows)} · "
              f"{sum(r.get('cost_usd') or 0 for r in rows):.3f}달러 · {meta['sec']:.0f}초 · rc {meta['rc']} · "
              f"모델 {sorted({str(r.get('model')) for r in rows})}")


if __name__ == "__main__":
    arm = sys.argv[1]
    raise SystemExit(show() if arm == "show" else run(arm))
