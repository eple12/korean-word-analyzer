"""분석 결과를 웹 화면용 JSON 으로 바꾼다. 로컬 서버와 배포판(Pyodide)이 함께 쓴다."""
import json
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


def as_tree(node):
    leaf = not node.children
    verdict, detail = (LEAF[node.kind], "") if leaf else split_verdict(core.classify(node))
    return {
        "form": node.form,
        "type": node.kind if leaf else "complex",
        "verdict": verdict,
        "detail": detail,
        "pos": core.shown_pos(node) if leaf and node.kind in ("word", "stem") else "",
        "guess": node.ev == "추정",
        "note": clean(node.note),
        "children": [as_tree(child) for child in node.children],
    }


def candidate(node, guess):
    verdict, detail = split_verdict(core.classify(node)) if node.children else ("단일어", "")
    meta = node.meta
    return {
        "guess": guess,
        "bracket": core.bracket(node) if node.children else node.form,
        "verdict": verdict,
        "detail": detail,
        "tree": as_tree(node) if node.children else None,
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
        candidates.append(candidate(node, not listed))
        for alt in node.alts:
            alt.meta = node.meta
            candidates.append(candidate(alt, True))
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
