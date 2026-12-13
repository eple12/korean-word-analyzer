"""추정 퍼센트의 가중치를 만들어 view.py 에 적는다.  python analyzer/calibrate.py

사전에 붙임표가 있는 단어를 모르는 척하고 추정시킨 뒤, 점수 차이, 짜임, 길이와
실제 적중 여부의 관계를 로지스틱 회귀로 맞춘다. 5분의 1은 맞추는 데 쓰지 않고 검증에 쓴다.
"""
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import analyze as core  # noqa: E402
import view  # noqa: E402

SAMPLE, L2 = 30000, 1.0


def collect():
    """[(단어 번호, 특징, 적중, 1순위 여부)]"""
    pool = core.query("SELECT split, surface FROM entry WHERE wtype IN ('고유어','혼종어') AND split LIKE '%-%' "
                      "AND general=1 AND pos IN ('명사','동사','형용사') AND length(surface) BETWEEN 3 AND 8 ORDER BY code")
    pool = [(split, surface) for split, surface in pool if split.count("-") == 1]
    random.seed(2026)
    real_entries, real_examples, real_count = core.entries, core.examples, core.count
    rows = []
    for number, (split, surface) in enumerate(random.sample(pool, min(SAMPLE, len(pool)))):
        a, b = split.split("-")
        # 맞히려는 단어 자신은 사전에서 지운다
        core.entries = lambda s, _w=surface: () if s == _w else real_entries(s)
        core.examples = lambda w, _w=surface: set() if w == _w else real_examples(w)
        core.count = lambda p, side, _a=a, _b=b: max(0, real_count(p, side) - ((p, side) in {(_a, "L"), (_b, "R")}))
        core.guess.cache_clear()
        guesses = [g for g in core.guess(surface) if g[1].children]
        cuts = []
        for _, node in guesses:
            if view.cut_of(node) not in cuts + [None]:
                cuts.append(view.cut_of(node))
        for rank, cut in enumerate(cuts):
            rows.append((number, view.features(surface, cut, guesses), cut == len(a), rank == 0))
    core.entries, core.examples, core.count = real_entries, real_examples, real_count
    core.guess.cache_clear()
    return rows


def solve(matrix, vector):
    n = len(vector)
    m = [row + [v] for row, v in zip(matrix, vector)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[pivot] = m[pivot], m[i]
        for r in range(i + 1, n):
            f = m[r][i] / m[i][i]
            if f:
                m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    out = [0.0] * n
    for i in range(n - 1, -1, -1):
        out[i] = (m[i][n] - sum(m[i][j] * out[j] for j in range(i + 1, n))) / m[i][i]
    return out


def fit(rows):
    """뉴턴법 로지스틱 회귀 (L2 규제)."""
    names = sorted({name for _, x, _, _ in rows for name in x})
    index = {name: i for i, name in enumerate(names)}
    weights = [0.0] * len(names)
    for _ in range(12):
        gradient = [-L2 * w for w in weights]
        hessian = [[L2 if i == j else 0.0 for j in range(len(names))] for i in range(len(names))]
        for _, x, ok, _ in rows:
            items = [(index[k], v) for k, v in x.items()]
            p = view.probability(x, {names[i]: weights[i] for i, _ in items})
            for i, v in items:
                gradient[i] += (ok - p) * v
                for j, u in items:
                    hessian[i][j] += p * (1 - p) * v * u
        weights = [w + d for w, d in zip(weights, solve(hessian, gradient))]
    return {name: round(w, 4) for name, w in zip(names, weights)}


def report(rows, weights, title):
    print(f"-- {title}: {len(rows)}건")
    error = 0.0
    for low in range(0, 100, 10):
        bin_ = [(view.probability(x, weights), ok) for _, x, ok, _ in rows
                if low <= view.probability(x, weights) * 100 < low + 10]
        if bin_:
            predicted = sum(p for p, _ in bin_) / len(bin_)
            actual = sum(ok for _, ok in bin_) / len(bin_)
            error += abs(predicted - actual) * len(bin_) / len(rows)
            print(f"   표시 {predicted:4.0%}  실제 {actual:4.0%}  ({len(bin_)}건)")
    print(f"   평균 오차 {error:.1%}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows = collect()
    train = [r for r in rows if r[0] % 5]
    held = [r for r in rows if not r[0] % 5]
    weights = fit(train)
    report([r for r in held if r[3]], weights, "검증: 1순위")
    report([r for r in held if not r[3]], weights, "검증: 2순위 이하")
    path = HERE / "view.py"
    source, count = re.subn(r"(?m)^WEIGHTS = .*$", lambda m: "WEIGHTS = " + json.dumps(weights, ensure_ascii=False),
                            path.read_text(encoding="utf-8"))
    assert count == 1
    path.write_text(source, encoding="utf-8", newline="\n")
    print(f"view.py 갱신 (가중치 {len(weights)}개)")


if __name__ == "__main__":
    main()
