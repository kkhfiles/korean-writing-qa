"""M2 — 공개 정책뉴스 40편(원문과 결함 삽입본)으로 일반 결함 회수, 헛짚음, 수정안 일치를 잰다.

11-04 측정(`runs/bench-external-20261031/bench_inject.py`)과 같은 문서, 같은 판정기 호출(`systems.run_l2`), 같은 채점.
결과는 그 측정 폴더에 새 이름(`<칸>-1216`)으로 둔다 — 옛 결과를 덮지 않는다.

    python -X utf8 runs/judge-sol-credit-20261216/m2_d2.py run opus-low [--jobs 4]
    python -X utf8 runs/judge-sol-credit-20261216/m2_d2.py run sol-high [--jobs 2]
    python -X utf8 runs/judge-sol-credit-20261216/m2_d2.py score
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BENCH = REPO / "runs/bench-external-20261031"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(BENCH))
import sol_credit  # noqa: E402
import systems  # noqa: E402
import bench_inject  # noqa: E402
from common import apply_fixes, boot, finding_range, overlaps  # noqa: E402

SUFFIX = "-1216"
STOP = {"hit": False}


def budget_hit(work: Path) -> bool:
    log = work / "judge.jsonl"
    if not log.exists():
        return False
    return any("쓸 키 없음" in str(json.loads(l).get("error") or "") for l in log.open(encoding="utf-8") if l.strip())


def one(arm: str, d: dict, kind: str) -> None:
    name = f"l2-{arm}{SUFFIX}"
    out = bench_inject.OUT / f"runs/{d['id']}/{kind}"
    f = out / f"{name}.json"
    if f.exists() and not json.loads(f.read_text(encoding="utf-8")).get("error"):
        return
    if STOP["hit"]:
        return
    vendor, _, effort = arm.partition("-")
    if vendor == "sol" and not sol_credit.spent_today()["ok"]:
        STOP["hit"] = True
        print("⛔ 크레딧 오늘 예산 넘음 — 멈춤", flush=True)
        return
    work = out / f"work-{name}"
    if work.exists():
        import shutil
        shutil.rmtree(work)
    if vendor == "sol":
        os.environ["SOL_ARM"] = f"m2:{arm}:{d['id']}:{kind}"
        r = systems.run_l2(d[kind], work, model=arm, scope="narrow", name=name)
    else:
        r = systems.run_l2(d[kind], work, model=vendor, scope="narrow", thinking=effort, name=name)
    if vendor == "sol" and budget_hit(work):
        STOP["hit"] = True
        print(f"⛔ 크레딧 예산에 닿음 — {d['id']} {kind} 버림", flush=True)
        return
    out.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(r.dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    print(name, kind, d["id"], f"{r.seconds:.0f}초", len(r.findings), f"{r.cost_usd or 0:.3f}$",
          (r.error or "")[:80], flush=True)


def run(arm: str, jobs: int, docs: int = 0) -> int:
    if arm.startswith("sol"):
        systems.JUDGE = HERE / "judge_sol.py"     # 판정기를 그대로 부르되 호출만 크레딧으로
    tasks = [(arm, d, kind) for d in bench_inject.built()[:docs or None] for kind in ("clean", "injected")]
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        list(ex.map(lambda t: one(*t), tasks))
    return 5 if STOP["hit"] else 0


def fix_agreement(name: str) -> dict:
    """짚은 심은 결함 가운데 수정안을 적용하면 원문 줄로 돌아가는 비율 — 문서 단위 부트스트랩."""
    per_doc, fam_tot = {}, {}
    for d in bench_inject.built():
        fi = bench_inject.OUT / f"runs/{d['id']}/injected/{name}.json"
        if not fi.exists():
            continue
        ri = json.loads(fi.read_text(encoding="utf-8"))
        a = b = 0
        for x in d["inj"]:
            if x["family"] == "F5":
                continue
            fl = [f for f in ri["findings"] if f["line"] == x["line"]]
            span = tuple(x["span"]) if x["span"] else (0, len(x["after"]))
            hit = [f for f in fl if (r := finding_range(f, x["after"])) and overlaps(span, r, 0)]
            if not hit:
                continue
            fixed = apply_fixes(x["after"], [f for f in fl if f.get("fix") is not None])
            ok = " ".join(fixed.split()) == " ".join(x["before"].split())
            a, b = a + ok, b + 1
            fa, fb = fam_tot.get(x["family"], (0, 0))
            fam_tot[x["family"]] = (fa + ok, fb + 1)
        per_doc[d["id"]] = (a, b)
    return {"F1~F4": boot(per_doc), "갈래별": {k: f"{a}/{b}" for k, (a, b) in sorted(fam_tot.items())},
            "_per_doc": per_doc}


def score() -> dict:
    names = [f"l2-opus-low{SUFFIX}", f"l2-sol-high{SUFFIX}", f"l2-sol-medium{SUFFIX}", f"l2-sol-low{SUFFIX}", "l2-opus-low"]
    t = bench_inject.score(names)
    for n in names:
        if n in t:
            t[n]["수정안 일치(원문 복원)"] = fix_agreement(n)
    return t


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("arm")
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--docs", type=int, default=0, help="앞에서부터 이만큼만(0 = 전부)")
    s = sub.add_parser("score")
    s.add_argument("--json", type=Path)
    a = ap.parse_args()
    if a.cmd == "run":
        return run(a.arm, a.jobs, a.docs)
    t = score()
    for n, v in t.items():
        print(n, "엄격 F1~F4", [round(x, 3) for x in v["회수율(엄격)"]["F1~F4"]],
              "원문 지적/1천자", [round(x, 2) for x in v["원문 지적 밀도(1천 자당)"]],
              "수정안 일치", [round(x, 3) for x in v["수정안 일치(원문 복원)"]["F1~F4"]],
              v["수정안 일치(원문 복원)"]["갈래별"], v["비용"])
    if a.json:
        a.json.write_text(json.dumps(t, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
