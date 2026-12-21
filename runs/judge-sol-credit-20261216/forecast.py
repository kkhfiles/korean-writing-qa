"""전환했을 때 만료일까지 쓸 금액 — 실사용 기록의 Claude 판정 토큰을 M2 에서 잰 토큰 비율로 sol 토큰으로 바꿔 계산.

입력은 캐시 없음으로 잡는다(측정 호출에서 캐시가 거의 맞지 않음). 재판정의 비율은 재지 않아 첫 판정 비율을 그대로 쓴다.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import json  # noqa: E402
import m2_extra  # noqa: E402
import sol_credit  # noqa: E402
import real_use  # noqa: E402
from m2_d2 import bench_inject  # noqa: E402

judge = real_use.judge
docs = bench_inject.built()[:20]
rows = [json.loads(x) for x in Path(judge.LOG).open(encoding="utf-8") if x.strip()]
rows = [r for r in rows if r["at"] >= real_use.SINCE and r.get("ok")]
days = len({r["at"][:10] for r in rows})
claude = [r for r in rows if "sol" not in str(r.get("model"))]
sol = [r for r in rows if "sol" in str(r.get("model"))]
money = lambda i, o: (i * real_use.IN + o * real_use.OUT) / 1e6  # noqa: E731
already = sum(money(judge.input_total(r), r.get("output_tokens") or 0) for r in sol)
tot = lambda n, k: sum(m2_extra.read(d, s, n)[k] for d in docs for s in ("clean", "injected"))  # noqa: E731
base = "l2-opus-low-1216"
left = sol_credit.spent_today()["workdays_left"]   # 장부가 센 만료 전 남은 업무일
print(f"기록이 있는 날 {days}일 · Claude 판정 {len(claude)}회 · sol 판정 {len(sol)}회(환산 {already:.2f}달러, 하루 {already / days:.2f})")
for arm in ("sol-low", "sol-medium", "sol-high"):
    n = f"l2-{arm}-1216"
    ri, ro = tot(n, "in_tok") / tot(base, "in_tok"), tot(n, "out_tok") / tot(base, "out_tok")
    moved = sum(money(judge.input_total(r) * ri, (r.get("output_tokens") or 0) * ro) for r in claude)
    jobs, last = [], {}
    for r in sorted(rows, key=lambda r: r["when"]):
        g = last.get(r["key"])
        if g is None or r["when"] - g[0] > judge.WORK_GAP_S:
            g = [0, 0.0]
            jobs.append(g)
            last[r["key"]] = g
        g[0] = r["when"]
        k = (1, 1) if "sol" in str(r.get("model")) else (ri, ro)
        g[1] += money(judge.input_total(r) * k[0], (r.get("output_tokens") or 0) * k[1])
    v = [g[1] for g in jobs]
    print(f"{arm}: 입력 비율 {ri:.2f} · 출력 비율 {ro:.2f} · Claude 판정을 옮기면 {moved:.2f}달러 · 모두 합쳐 하루 {(moved + already) / days:.2f}달러 · "
          f"남은 업무일 {left:g}일 {(moved + already) / days * left:.0f}달러 · 문서 작업 한 건 중앙값 {real_use.q(v, .5):.2f} · 90번째 {real_use.q(v, .9):.2f}")
