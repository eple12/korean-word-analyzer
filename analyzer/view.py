"""분석 결과를 웹 화면용 JSON 으로 바꾼다. 로컬 서버와 배포판(Pyodide)이 함께 쓴다."""
import json
import math
import re

import analyze as core

MAX_INPUT = 30
LEAF = {"word": "어근", "stem": "어근", "root": "어근", "prefix": "접두사", "suffix": "접미사",
        "ending": "어미", "sai": "사이시옷", "unknown": "?"}


def clean(text):
    """사전 뜻풀이의 태그를 지우고 가운뎃점은 쉼표로 바꾼다."""
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s*[·ㆍ‧・]\s*", ", ", text)


def split_verdict(verdict):
    match = re.match(r"^(.*?)(?: \((.*)\))?$", verdict)
    return match.group(1), match.group(2) or ""


# ───────────────────────── 추정 퍼센트 ─────────────────────────
# "처음 갈라지는 자리"가 사전의 붙임표와 같을 확률. 가중치는 calibrate.py 가 채운다.
WEIGHTS = {"alone": 2.7767, "bias": 0.0994, "first": -0.7469, "lead": 1.0087, "length=3": 0.2634, "length=4": 0.1456, "length=5": -0.0287, "length=6": -0.1098, "length=7": -0.1713, "shape=adv+noun": -1.1258, "shape=adv+stem": -2.3341, "shape=adv+suffix": 4.3993, "shape=det+noun": 0.8613, "shape=det+stem": -0.6543, "shape=det+suffix": -0.2158, "shape=noun+adv": -0.8034, "shape=noun+det": -0.846, "shape=noun+noun": -0.0152, "shape=noun+stem": -2.0373, "shape=noun+suffix": 2.3971, "shape=root+suffix": 3.4455, "shape=stem+adv": -0.0631, "shape=stem+noun": -2.514, "shape=stem+stem": -1.4667, "shape=stem+suffix": -0.5124, "shape=관형사형+noun": 0.5339, "shape=연결형+noun": 0.0399, "shape=연결형+stem": 1.0105}


def cut_of(node):
    """이 노드가 처음 갈라지는 자리(글자 수). 자리를 잴 수 없으면 None."""
    if len(node.children) < 2 or node.has("sai"):
        return None
    right = node.children[-1]
    text = right.form.strip("-")
    if right.kind == "stem" and node.surface.endswith("다"):
        text += "다"
    cut = len(node.surface) - len(text)
    return cut if 0 < cut < len(node.surface) else None


def shape_of(node):
    left, right = node.children[0], node.children[-1]
    return core.category(left) + "+" + ("suffix" if right.kind == "suffix" else core.category(right))


def features(surface, cut, guesses):
    """guesses: core.guess 의 결과. 그 자리를 지지하는 후보가 없으면 None."""
    guesses = [(score, node, cut_of(node)) for score, node in guesses if node.children]
    same = [(score, node) for score, node, at in guesses if at == cut]
    if not same:
        return None
    best, node = max(same, key=lambda f: f[0])
    others = [score for score, _, at in guesses if at not in (cut, None)]
    x = {"bias": 1.0, "shape=" + shape_of(node): 1.0, f"length={min(len(surface), 7)}": 1.0}
    if others:
        lead = best - max(others)
        x["lead"] = math.copysign(math.log1p(abs(lead)), lead)
        x["first"] = 1.0 if lead >= 0 else 0.0
    else:
        x["alone"] = 1.0
    return x


def probability(x, weights):
    z = sum(weights.get(name, 0.0) * value for name, value in x.items())
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def confidence(node):
    """추정한 나눔의 퍼센트. 두 글자(나눌 자리가 하나뿐)처럼 잴 수 없으면 None."""
    cut = cut_of(node)
    if cut is None or node.tag or not 3 <= len(node.surface) <= core.MAX_UNKNOWN:
        return None
    x = features(node.surface, cut, core.guess(node.surface))
    if x is None:
        return None
    return max(1, min(99, round(100 * probability(x, WEIGHTS))))


def sureness(node, listed_root=False):
    """"사전" (붙임표 그대로), 퍼센트, 또는 None."""
    if listed_root or node.ev == "사전":
        return "사전"
    return confidence(node) if node.children else None


def as_tree(node, listed_root=False):
    leaf = not node.children
    verdict, detail = (LEAF[node.kind], "") if leaf else split_verdict(core.classify(node))
    return {
        "form": node.form,
        "type": node.kind if leaf else "complex",
        "verdict": verdict,
        "detail": detail,
        "pos": core.shown_pos(node) if leaf and node.kind in ("word", "stem") else "",
        "guess": node.ev == "추정" and not listed_root,
        "sure": sureness(node, listed_root) if node.children else None,
        "note": clean(node.note),
        "children": [as_tree(child) for child in node.children],
    }


def candidate(node, guess, listed=False):
    verdict, detail = split_verdict(core.classify(node)) if node.children else ("단일어", "")
    meta = node.meta
    return {
        "guess": guess,
        "bracket": core.bracket(node) if node.children else node.form,
        "verdict": verdict,
        "detail": detail,
        "tree": as_tree(node, listed) if node.children else None,
        # 다른 분석(2순위)은 첫 나눔만 사전과 같고 안쪽이 추정이라 퍼센트를 붙이지 않는다
        "sure": None if listed and guess else sureness(node, listed),
        "pos": meta.get("pos", "").replace(",", ", "),
        "wtype": meta.get("wtype", ""),
        "split": meta.get("split", ""),
        "glosses": [clean(g) for g in meta.get("glosses", [])],
        "more": meta.get("more", 0),
    }


def run(word):
    results = core.analyze(word)
    candidates = []
    for title, node, _ in results:
        if node is None:
            return {"word": word, "error": title, "candidates": []}
        listed = title == "사전 표제어"
        candidates.append(candidate(node, not listed, listed))
        for alt in node.alts:
            alt.meta = node.meta
            candidates.append(candidate(alt, True, listed))
    # 구조가 나뉘는 결과를 단일어보다 앞에 둔다
    candidates.sort(key=lambda c: (c["tree"] is None, c["guess"]))
    return {"word": word, "error": "", "candidates": candidates}


def respond(word):
    word = word.strip()
    if not word or len(word) > MAX_INPUT:
        return {"word": word, "error": f"1~{MAX_INPUT}자로 입력하세요", "candidates": []}
    return run(word)


def respond_json(word):
    return json.dumps(respond(word), ensure_ascii=False)
