"""M2 보조 채점 — 결과를 보고 더한 것(탐색적). 미리 정한 채점은 `m2_d2.py score` 가 낸다.

- **짝 비교** — 두 판정기가 모두 끝낸 문서만으로 원문 지적 밀도와 엄격 회수의 차(문서 단위 짝 부트스트랩)
- **결함 부분 수정** — 심은 곳을 짚은 지적 가운데 인용이 가장 짧은 하나의 수정안만 보고, 심은 글자 조각(앞뒤 2자를
  붙인 것)이 사라졌는지 셈. 미리 정한 「줄 전체가 원문으로 돌아감」은 같은 줄의 다른 곳을 함께 고치면 틀린 것으로
  세어, 지적이 많은 판정기에 불리함
- **원문 지적의 크기** — 원문 글자 가운데 지적이 덮은 비율, 원문 지적의 갈래

    python -X utf8 runs/judge-sol-credit-20261216/m2_extra.py sol-high [sol-low …]
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import m2_d2  # noqa: E402
from common import boot_diff, hangul, is_local  # noqa: E402
from m2_d2 import bench_inject, finding_range, overlaps  # noqa: E402

BASE = "l2-opus-low-1216"


def read(d: dict, kind: str, name: str) -> dict | None:
    f = bench_inject.OUT / f"runs/{d['id']}/{kind}/{name}.json"
    if not f.exists():
        return None
    r = json.loads(f.read_text(encoding="utf-8"))
    return None if r.get("error") else r


def measure(name: str, docs: list[dict]) -> dict:
    noise, strict = {}, {}
    touched = total = 0
    fixed = seen = 0
    covered = chars = 0
    kinds = collections.Counter()
    for d in docs:
        rc, ri = read(d, "clean", name), read(d, "injected", name)
        noise[d["id"]] = (len(rc["findings"]), sum(hangul(x) for x in d["clean"]) / 1000)
        for n, line in enumerate(d["clean"], 1):
            mark = set()
            for f in rc["findings"]:
                if f["line"] == n and (r := finding_range(f, line)):
                    mark |= set(range(*r))
            covered += len(mark)
            chars += len(line)
        kinds.update(f["kind"].replace("고칠 ", "") for f in rc["findings"])
        a = b = 0
        for x in d["inj"]:
            if x["family"] == "F5":
                continue
            b += 1
            s = tuple(x["span"]) if x["span"] else (0, len(x["after"]))
            total += 1
            touched += any(f["line"] == x["line"] and (r := finding_range(f, x["after"])) and overlaps(s, r)
                           for f in ri["findings"])
            hits = [(r, f) for f in ri["findings"] if f["line"] == x["line"]
                    and (r := finding_range(f, x["after"])) and overlaps(s, r, 0) and is_local(r, x["after"])]
            a += bool(hits)
            hits = [(r, f) for r, f in hits if f.get("fix") is not None]
            if hits:
                seen += 1
                (lo, hi), f = min(hits, key=lambda h: h[0][1] - h[0][0])
                bad = x["after"][max(0, s[0] - 2):s[1] + 2]
                new = x["after"][:lo] + str(f["fix"]) + x["after"][hi:]
                fixed += bad not in new
        strict[d["id"]] = (a, b)
    return {"noise": noise, "strict": strict, "touched": (touched, total), "fixed": (fixed, seen), "covered": covered / chars, "kinds": kinds}


def main() -> None:
    for arm in sys.argv[1:]:
        name = f"l2-{arm}{m2_d2.SUFFIX}"
        docs = [d for d in bench_inject.built()
                if all(read(d, k, n) for k in ("clean", "injected") for n in (BASE, name))]
        a, b = measure(name, docs), measure(BASE, docs)
        ratio = lambda m: sum(v[0] for v in m.values()) / sum(v[1] for v in m.values())  # noqa: E731
        print(f"== {arm} 대 opus-low · 짝지은 문서 {len(docs)}편")
        for label, k in (("원문 지적 밀도(1천 자당)", "noise"), ("엄격 회수 F1~F4", "strict")):
            p, lo, hi = boot_diff(a[k], b[k])
            print(f"  {label}: {ratio(a[k]):.3f} 대 {ratio(b[k]):.3f} · 차 {p:+.3f} [{lo:+.3f} ~ {hi:+.3f}]")
        print(f"  인용 길이를 안 따진 회수: {a['touched'][0]}/{a['touched'][1]} 대 {b['touched'][0]}/{b['touched'][1]}")
        print(f"  결함 부분 수정: {a['fixed'][0]}/{a['fixed'][1]} 대 {b['fixed'][0]}/{b['fixed'][1]}")
        print(f"  원문 글자 가운데 지적이 덮은 비율: {a['covered']:.1%} 대 {b['covered']:.1%}")
        print("  원문 지적 갈래:", a["kinds"].most_common(6), "\n    기준:", b["kinds"].most_common(6))


if __name__ == "__main__":
    main()
