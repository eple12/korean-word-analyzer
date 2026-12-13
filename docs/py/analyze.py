"""표준국어대사전 기반 단어 형성 분석기 (시제품).

사용법:
    python analyzer/analyze.py 해품이꽃 해돋이      # 단어를 바로 분석
    python analyzer/analyze.py                      # 하나씩 입력하며 분석

원칙: 표제어는 사전의 붙임표를 그대로 따르고, 붙임표가 말해 주지 않는 부분과
사전에 없는 말만 규칙과 유추로 채운다. 어디서 온 판단인지 [ ] 안에 표시한다.
"""
import math
import re
import sqlite3
import sys
from collections import namedtuple
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

DB = Path(__file__).resolve().parent / "stdict.db"
MAX_UNKNOWN = 12  # 사전에 없는 말은 이 글자 수까지만 분석

Entry = namedtuple("Entry", "code split surface num wtype pos hanja etym general defs")
Affix = namedtuple("Affix", "code form kind label hanja defs")

PREDICATES = ("동사", "형용사")
NOMINALIZERS = {"음", "이", "기", "개"}
CAUSATIVE = {"이", "히", "리", "기", "우", "구", "추"}
ROLE = {"word": "어근", "stem": "어근", "root": "어근", "prefix": "접사", "suffix": "접사",
        "ending": "어미", "sai": "사이시옷", "unknown": "?"}
CON = None


@dataclass
class Node:
    form: str                 # 화면에 보일 꼴 (품-, -이, 해품이 ...)
    kind: str                 # ROLE 의 키 또는 'complex'
    pos: str = ""
    children: list = field(default_factory=list)
    ev: str = ""              # 근거: 사전 / 대조 / 용례 / 추정
    note: str = ""
    tag: str = ""             # 관형사형 / 연결형
    alts: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def surface(self):
        return self.form.strip("-")

    def has(self, kind):
        return any(c.kind == kind for c in self.children)

    def morphemes(self):
        return sum(c.morphemes() for c in self.children) if self.children else 1


# ───────────────────────── 사전 조회 ─────────────────────────
def query(sql, *args):
    global CON
    if CON is None:
        if not DB.exists():
            sys.exit("먼저 DB를 만들어 주세요:  python analyzer/build_db.py")
        CON = sqlite3.connect(DB, check_same_thread=False)  # 웹 서버는 잠금으로 순서를 지킨다
    return CON.execute(sql, args).fetchall()


@lru_cache(maxsize=None)
def entries(surface):
    return tuple(Entry(*row) for row in query("SELECT * FROM entry WHERE surface=?", surface))


def is_predicate(entry):
    return any(p in PREDICATES for p in entry.pos.split(",")) and entry.surface.endswith("다")


def words(surface):
    """체언·수식언 등 (용언·어근·조사 전용 항목 제외)."""
    skip = {"조사", "품사 없음", "보조 동사", "보조 형용사"}
    return [e for e in entries(surface)
            if not is_predicate(e) and not set(e.pos.split(",")) <= skip]


def verbs(surface):
    return [e for e in entries(surface) if is_predicate(e)]


def roots(surface):
    return [e for e in entries(surface) if e.pos == "품사 없음" and "어근" in e.defs]


@lru_cache(maxsize=None)
def affixes(form, kind):
    return tuple(Affix(*row) for row in query("SELECT * FROM affix WHERE form=? AND kind=?", form, kind))


@lru_cache(maxsize=None)
def examples(word):
    return {code for (code,) in query("SELECT code FROM affix_example WHERE word=?", word)}


@lru_cache(maxsize=None)
def count(part, side):
    rows = query("SELECT n FROM part_count WHERE part=? AND side=?", part, side)
    return rows[0][0] if rows else 0


@lru_cache(maxsize=None)
def attach(suffix, base):
    rows = query("SELECT n FROM attach WHERE suffix=? AND base=?", suffix, base)
    return rows[0][0] if rows else 0


@lru_cache(maxsize=None)
def template(suffix, shape):
    rows = query("SELECT n, example FROM template WHERE suffix=? AND shape=?", suffix, shape)
    return rows[0] if rows else (0, "")


# ───────────────────────── 한글 처리 ─────────────────────────
def decompose(ch):
    x = ord(ch) - 0xAC00
    return (x // 588, x % 588 // 28, x % 28) if 0 <= x < 11172 else None


def with_final(ch, final):
    lead, vowel, _ = decompose(ch)
    return chr(0xAC00 + lead * 588 + vowel * 28 + final)


NIEUN, RIEUL, SIOT = 4, 8, 19


def adnominal(text_):
    """관형사형으로 읽을 수 있으면 [(어간, 어미)] 를 돌려준다."""
    found = []
    last = text_[-1]
    d = decompose(last)
    if len(text_) > 1 and last in "은는을":
        found.append((text_[:-1], "-" + last))
    if d and d[2] in (NIEUN, RIEUL):
        ending = "-ㄴ" if d[2] == NIEUN else "-ㄹ"
        base = text_[:-1] + with_final(last, 0)
        found.append((base, ending))
        found.append((text_[:-1] + with_final(last, RIEUL), ending))  # ㄹ 탈락 (살 → 산)
    return [(s, e) for s, e in found if verbs(s + "다")]


def connective(text_):
    """연결형(-아/-어/-고 ...)으로 읽을 수 있으면 [(어간, 어미)]."""
    found = []
    for (code,) in query("SELECT code FROM conj WHERE form=?", text_):
        split, = query("SELECT surface FROM entry WHERE code=?", code)[0]
        stem = split[:-1]
        d = decompose(text_[-1])
        if d and d[2] == 0 and d[1] in (0, 1, 4, 5, 6, 9, 10, 14):  # 아/어 계열 모음으로 끝남
            found.append((stem, "-아/어"))
    if len(text_) > 1 and text_[-1] in "아어고게" and verbs(text_[:-1] + "다"):
        found.append((text_[:-1], "-" + text_[-1]))
    return found


# ───────────────────────── 사전 붙임표 따라가기 ─────────────────────────
CJK_RANGES = ((0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0x20000, 0x3FFFF))


def is_cjk(text_):
    return bool(text_) and all(any(lo <= ord(c) <= hi for lo, hi in CJK_RANGES) for c in text_)


def hanja_slice(entry, start, end):
    """부분의 한자. ''=고유어, None=알 수 없음(거르지 않음)."""
    if not entry.hanja:
        return "" if entry.wtype == "고유어" else None
    if len(entry.hanja) != len(entry.surface):
        return None
    piece = entry.hanja[start:end]
    if is_cjk(piece):
        return piece
    return "" if all(decompose(c) for c in piece) else None


def hanja_ok(candidate_hanja, piece, surface):
    if piece is None:
        return True
    if piece == "":
        return not candidate_hanja or candidate_hanja == surface
    return candidate_hanja == piece


def main_group(found):
    """동음이의어 가운데 대표로 삼을 (같은 붙임표를 가진) 묶음."""
    groups = {}
    for e in found:
        groups.setdefault(e.split, []).append(e)
    return max(groups.values(), key=lambda g: (any(e.general for e in g), len(g)))


def joined_pos(group):
    seen = []
    for e in group:
        seen += [p for p in e.pos.split(",") if p not in seen]
    return ",".join(seen)


def homonym_note(found):
    if len(found) == 1:
        gloss = found[0].defs.split(" / ")[0]
        return gloss if len(gloss) <= 30 else gloss[:29] + "…"
    return f"동음이의어 {len(found)}개"


def from_entries(group, depth, found=None):
    """표제어 묶음 → 구조."""
    e = group[0]
    pos = joined_pos(group)
    pred = is_predicate(e)
    if e.split.count("-") == 1 and depth < 5:
        return split_node(group, depth)
    if pred:
        return Node(e.surface[:-1] + "-", "stem", pos, ev="대조", note=homonym_note(found or group))
    return Node(e.surface, "word", pos, ev="대조", note=homonym_note(found or group))


def split_node(group, depth):
    """사전의 붙임표 한 곳을 따라 두 조각을 분석해 잇는다."""
    e = group[0]
    a, b = e.split.split("-")
    pred = is_predicate(e)
    defs = " ".join(x.defs for x in group)
    first = joined_pos(group).split(",")[0]
    product = "동사" if pred else first
    common = dict(defs=defs, whole=e.surface, pred=pred, depth=depth + 1, product=product)
    etym = " ".join(x.etym for x in group)
    lefts = part(a, "L", hanja=hanja_slice(e, 0, len(a)), etym=etym, other=b, **common)
    rights = part(b, "R", hanja=hanja_slice(e, len(a), len(e.surface)), **common)
    (top, left, right), *rest = rank_pairs(lefts, rights, pred)
    node = Node(e.surface, "complex", joined_pos(group), [left, right], ev="사전")
    for score, l2, r2 in rest[:4]:
        if score > top - 10 and bracket(Node("", "complex", children=[l2, r2])) != bracket(node):
            node.alts.append(Node(e.surface, "complex", node.pos, [l2, r2], ev="추정"))
    node.alts = node.alts[:1]
    return node


def rank_pairs(lefts, rights, pred):
    pairs = []
    for sl, l in lefts:
        for sr, r in rights:
            score = sl + sr
            if r.kind == "suffix":
                if l.tag == "관형사형":  # 늙은-이 의 '이'는 접사가 아니라 의존 명사
                    score -= 60
                if l.kind == "prefix":
                    score -= 80
                base = "stem" if category(l) == "stem" else "noun" if category(l) == "noun" else None
                total = attach(r.surface, "stem") + attach(r.surface, "noun")
                if base and total:
                    score += 8 * attach(r.surface, base) / total
                causative = pred and r.form.endswith("-") and r.surface in CAUSATIVE
                if category(l) == "stem" and (causative or (not pred and r.surface in NOMINALIZERS)):
                    score += 25
            pairs.append((score, l, r))
    return sorted(pairs, key=lambda p: -p[0])


def mentions(defs, word):
    return bool(re.search(rf"(?<![가-힣]){word}(?=(을|를|이|가|은|는|의|에|과|와|로|으로)?(?![가-힣]))", defs))


def verb_cue(defs, stem):
    return bool(re.search(rf"(?<![가-힣]){stem}(는|고|기|어|아|게|은|음)", defs))


def affix_candidate(form, kind, whole, hanja, product="명사"):
    """접사 후보 (점수, Node). 접사 용례에 그 말이 실려 있으면 결정적 근거."""
    found = [a for a in affixes(form, kind) if hanja_ok(a.hanja, hanja, form.rstrip("다"))]
    if not found:
        return None
    shown = examples(whole)
    maker = {"명사": "명사를 만드", "동사": "동사를 만드", "부사": "부사를 만드"}.get(product, "-")
    best = max(found, key=lambda a: (a.code in shown, maker in a.defs, not is_cjk(a.hanja)))
    score, ev = (150, "용례") if best.code in shown else (35 if kind == "pre" else 50, "대조")
    if hanja is None and is_cjk(best.hanja):
        score -= 15
    infix = best.label.rstrip("0123456789").endswith("-")
    label = (f"-{form}-" if infix else f"-{form}") if kind == "suf" else f"{form}-"
    senses = best.defs.split(" / ")
    gloss = next((d for d in senses if maker in d), senses[0])
    if best.code in shown or len(found) == 1 or maker in best.defs:
        note = gloss if len(gloss) <= 40 else gloss[:39] + "…"
    else:
        note = f"접사 항목 {len(found)}개"
    return score, Node(label, "prefix" if kind == "pre" else "suffix", "접사", ev=ev, note=note)


def inflected(text_, stem, ending, tag):
    note = homonym_note(verbs(stem + "다"))
    return Node(text_, "complex", tag,
                [Node(stem + "-", "stem", joined_pos(verbs(stem + "다")), ev="대조", note=note),
                 Node(ending, "ending", "어미", ev="추정")], ev="추정", tag=tag)


def part(p, side, *, defs, whole, pred, depth, hanja, product, etym="", other=""):
    """사전이 잘라 준 한 조각의 가능한 분석들 [(점수, Node)]."""
    found = []
    if pred and side == "R" and p.endswith("다"):
        full = affix_candidate(p, "suf", whole, hanja)
        if full:
            found.append((full[0] + 10, full[1]))
        infix = affix_candidate(p[:-1], "suf", whole, hanja)
        if infix and infix[1].form.endswith("-"):
            found.append(infix)
        if verbs(p):
            found.append((40, from_entries(main_group(verbs(p)), depth)))
        return found or [(1, Node(p, "root", "", ev="추정", note="사전에 없는 조각"))]

    cand = affix_candidate(p, "suf" if side == "R" else "pre", whole, hanja, product)
    if cand:
        found.append(cand)

    nouns = [e for e in words(p) if hanja_ok(e.hanja, hanja, p)]
    if nouns:
        free = 30 if side == "L" and not any("명사" in e.pos.split(",") for e in nouns) else 40
        score = free + (30 if p != whole and mentions(defs, p) else 0)
        score -= 0 if any(e.general for e in nouns) else 25
        found.append((score, from_entries(main_group(nouns), depth, nouns)))

    bound = [e for e in roots(p) if hanja_ok(e.hanja, hanja, p)]
    if bound:
        strength = 42 if affixes(other, "suf") else 24
        if bound[0].split.count("-") == 1 and depth < 5:
            found.append((strength, split_node(main_group(bound), depth + 1)))
        else:
            found.append((strength, Node(p, "root", "어근", ev="대조", note=homonym_note(bound))))

    if side == "L" and hanja in ("", None):
        if verbs(p + "다"):
            group = main_group(verbs(p + "다"))
            node = from_entries(group, depth, verbs(p + "다"))
            found.append((30 + (20 if verb_cue(defs, p) else 0), node))
        forms = connective(p) if pred else adnominal(p)
        if forms:
            stem, ending = forms[0]
            score = 20 if nouns else 45 if pred else 35
            found.append((score, inflected(p, stem, ending, "연결형" if pred else "관형사형")))

    d = decompose(p[-1])
    if side == "L" and d and d[2] == SIOT and not nouns and hanja in ("", None) and not affixes(p, "pre"):
        base = p[:-1] + with_final(p[-1], 0)
        if words(base):
            noun = from_entries(main_group(words(base)), depth + 1, words(base))
            found.append((38, Node(p, "complex", noun.pos,
                                   [noun, Node("-ㅅ", "sai", "", ev="추정")], ev="추정")))
    if side == "L" and d and d[2] == 0 and hanja in ("", None):
        full = p[:-1] + with_final(p[-1], RIEUL)
        dropped = None
        if pred and verbs(full + "다") and verb_cue(defs, full):
            dropped = from_entries(main_group(verbs(full + "다")), depth + 1, verbs(full + "다"))
        elif f"{full}+" in etym and words(full):
            dropped = from_entries(main_group(words(full)), depth + 1, words(full))
        if dropped:
            found.append((90, replace(dropped, note=f"'{p}'로 나타남 (ㄹ 탈락)", ev="추정")))

    headword = bool(nouns or bound or (side == "L" and verbs(p + "다")))
    if not headword and len(p) > 1 and depth < 5:
        found += sub_parts(p, side, defs=defs, whole=whole, pred=pred, depth=depth, hanja=hanja,
                           product=product)
    return found or [(1, Node(p, "root", "", ev="추정", note="사전에 없는 어근"))]


def sub_parts(p, side, *, defs, whole, pred, depth, hanja, product):
    """표제어가 아닌 조각(돋이, 젖먹, 갈빗)을 한 번 더 나눈다."""
    found = []
    for i in range(1, len(p)):
        a, b = p[:i], p[i:]
        na, nb = None if hanja is None else hanja[:i], None if hanja is None else hanja[i:]
        noun_a = [e for e in words(a) if hanja_ok(e.hanja, na, a)]
        noun_b = [e for e in words(b) if hanja_ok(e.hanja, nb, b)]
        verb_a = verbs(a + "다") if hanja in ("", None) else []
        verb_b = verbs(b + "다") if hanja in ("", None) else []
        suffix = affix_candidate(b, "suf", p, nb, product)
        prefix = affix_candidate(a, "pre", p, na)
        options = []
        if suffix and verb_a:
            options.append((25 + min(8, math.log1p(attach(b, "stem"))), from_entries(main_group(verb_a), depth + 1, verb_a), suffix[1]))
        if suffix and noun_a:
            options.append((20 + min(8, math.log1p(attach(b, "noun"))), from_entries(main_group(noun_a), depth + 1, noun_a), suffix[1]))
        if prefix and noun_b:
            options.append((22, prefix[1], from_entries(main_group(noun_b), depth + 1, noun_b)))
        if noun_a and verb_b:
            options.append((22 + 6 * verb_cue(defs, b) + 6 * mentions(defs, a), from_entries(main_group(noun_a), depth + 1, noun_a),
                            from_entries(main_group(verb_b), depth + 1, verb_b)))
        verb_like = verb_b and verb_cue(defs, b)
        if noun_a and noun_b and not verb_like:
            options.append((15, from_entries(main_group(noun_a), depth + 1, noun_a), from_entries(main_group(noun_b), depth + 1, noun_b)))
        if verb_b and verb_a and not suffix:
            score = 14 + 8 * verb_cue(defs, a) + 8 * verb_cue(defs, b)
            options.append((score, from_entries(main_group(verb_a), depth + 1, verb_a),
                            from_entries(main_group(verb_b), depth + 1, verb_b)))
        d_a = decompose(a[-1])
        if verb_b and d_a and d_a[2] == 0:
            full = a[:-1] + with_final(a[-1], RIEUL)
            verb_l = verbs(full + "다") if hanja in ("", None) else []
            if verb_l and verb_cue(defs, full):
                dropped = from_entries(main_group(verb_l), depth + 1, verb_l)
                dropped = replace(dropped, note=f"'{a}'로 나타남 (ㄹ 탈락)", ev="추정")
                options.append((30 + 8 * verb_cue(defs, b), dropped,
                                from_entries(main_group(verb_b), depth + 1, verb_b)))
        for score, x, y in options:
            if p in _example_words(x, y):
                score += 100
            balance = -1 if min(len(a), len(b)) == 1 and x.kind != "suffix" and y.kind != "suffix" else 0
            pos = x.pos if y.kind == "suffix" and category(x) != "stem" else y.pos
            if y.kind == "suffix" and category(x) == "stem":
                pos = "명사"
            found.append((score + balance, Node(p, "complex", pos, [x, y], ev="추정")))
    return sorted(found, key=lambda f: -f[0])[:3]


def _example_words(x, y):
    """x+y 중 접사 쪽 용례에 실린 말 목록."""
    result = set()
    for node in (x, y):
        if node.kind in ("prefix", "suffix"):
            kind = "pre" if node.kind == "prefix" else "suf"
            for a in affixes(node.surface, kind):
                result |= {w for (w,) in query("SELECT word FROM affix_example WHERE code=?", a.code)}
    return result


# ───────────────────────── 사전에 없는 말 ─────────────────────────
def leaf_score(node):
    score = -10 * node.morphemes()
    if not node.children and len(node.surface) == 1:
        score -= 6
    return score


@lru_cache(maxsize=None)
def guess(s):
    """사전에 없는 말의 가능한 구조를 점수순으로 [(점수, Node)]."""
    found = []
    predicate = s.endswith("다") and len(s) > 1
    usable = verbs(s) if predicate else words(s)
    if usable:
        node = from_entries(main_group(usable), 1, usable)
        found.append((leaf_score(node) - (0 if any(e.general for e in usable) else 8), node))

    for i in range(1, len(s)):
        a, b = s[:i], s[i:]
        found += guess_suffix(s, a, b)
        prefix = affix_candidate(a, "pre", s, None)
        if prefix:
            for score, right in guess(b)[:2]:
                found.append((score - 15 + (8 if prefix[1].ev == "용례" else 0),
                              Node(s, "complex", right.pos, [prefix[1], right], ev="추정")))
        found += guess_compound(s, a, b, predicate)

    unique = {}
    for score, node in sorted(found, key=lambda f: -f[0]):
        unique.setdefault(bracket(node), (score, node))
    return tuple(unique.values())[:5]


def guess_suffix(s, a, b):
    """a + 접미사 b"""
    found = []
    suffix = affix_candidate(b, "suf", s, None, "동사" if b.endswith("다") else "명사")
    if b.endswith("다") and len(b) > 1:
        if not suffix:
            infix = affix_candidate(b[:-1], "suf", s, None, "동사")
            suffix = infix if infix and infix[1].form.endswith("-") else None
    elif suffix and suffix[1].form.endswith("-"):
        suffix = None
    if not suffix:
        return found
    cost = -20 - (14 if suffix[0] < 50 else 0) + (10 if suffix[1].ev == "용례" else 0)
    predicate = b.endswith("다")

    def add(score, base, pos):
        score -= 10 * max(0, base.morphemes() - 1) if base.tag == "" else 0
        found.append((score, Node(s, "complex", pos, [base, suffix[1]], ev="추정")))

    pos = "동사,형용사" if predicate else "명사"
    b = suffix[1].surface
    if verbs(a + "다") and (attach(b, "stem") or predicate):
        add(cost + math.log1p(attach(b, "stem")), from_entries(main_group(verbs(a + "다")), 1, verbs(a + "다")), pos)
    if words(a) and (attach(b, "noun") or predicate):
        add(cost + math.log1p(attach(b, "noun")), from_entries(main_group(words(a)), 1, words(a)), pos)
    if roots(a):
        add(cost, Node(a, "root", "어근", ev="대조"), pos)
    for j in range(1, len(a)):  # [명사+어간]+접미사 (젖먹-이 식)
        n, v = a[:j], a[j:]
        many = template(b, "[NV]-X")[0]
        if many and words(n) and verbs(v + "다"):
            base = Node(a, "complex", "용언 어간",
                        [from_entries(main_group(words(n)), 1, words(n)),
                         from_entries(main_group(verbs(v + "다")), 1, verbs(v + "다"))], ev="추정")
            add(cost - 1 + math.log1p(many), base, pos)
    return found


def guess_compound(s, a, b, predicate):
    """a + b 두 단위의 합성"""
    lefts = [(sc, n) for sc, n in guess(a)[:3] if "접사" != n.pos]
    if verbs(a + "다"):
        node = from_entries(main_group(verbs(a + "다")), 1, verbs(a + "다"))
        lefts.append((leaf_score(node) - 4, node))
    forms = connective(a) if predicate else adnominal(a)
    if forms:
        node = inflected(a, *forms[0], "연결형" if predicate else "관형사형")
        lefts.append((-18, node))
    found = []
    for sl, left in lefts:
        for sr, right in guess(b)[:3]:
            if predicate != b.endswith("다") or (predicate and len(b) < 2):
                continue
            score = sl + sr - 1
            if not affixes(b, "suf"):
                score += math.log1p(count(b, "R"))
            if not affixes(a, "pre"):
                score += 0.5 * math.log1p(count(a, "L"))
            if category(left) == "noun" and right.has("suffix") and category(right.children[0]) == "stem":
                score += 0.8 * math.log1p(template(right.children[-1].surface, "N-[VX]")[0])
            found.append((score, Node(s, "complex", right.pos, [left, right], ev="추정")))
    return found


# ───────────────────────── 판정과 출력 ─────────────────────────
def category(node):
    if node.tag:
        return node.tag
    if node.kind == "stem":
        return "stem"
    if node.kind == "root":
        return "root"
    if node.has("sai"):
        return category(node.children[0])
    pos = node.pos.split(",")
    if any(p in ("명사", "대명사", "수사", "의존 명사") for p in pos):
        return "noun"
    if "관형사" in pos:
        return "det"
    if "부사" in pos:
        return "adv"
    if any(p in PREDICATES for p in pos) or node.pos == "용언 어간":
        return "stem"
    return "noun"


BASE_NAME = {"noun": "명사", "stem": "용언 어간", "root": "어근", "det": "관형사", "adv": "부사",
             "관형사형": "관형사형", "연결형": "연결형"}


def classify(node):
    """직접 구성 성분 둘을 보고 파생어/합성어를 판정한다."""
    if node.tag:
        return f"{node.tag} (활용)"
    if node.has("sai"):
        return "사이시옷 결합"
    left, right = node.children[0], node.children[-1]
    pred = any(p in PREDICATES for p in node.pos.split(",")) or category(right) == "stem"
    if left.kind == "prefix":
        return "파생어 (접두)"
    if right.kind == "suffix":
        base = category(left)
        result = "용언" if pred else node.pos.split(",")[0]
        if base == "root":
            change = "어근 파생"
        elif (base == "noun" and result.endswith("명사")) or (base == "stem" and pred):
            change = "품사 유지"
        else:
            change = f"{BASE_NAME[base].replace('용언 어간', '용언')}→{result}"
        return f"파생어 (접미, {change})"
    base = category(left)
    second = "용언" if pred else "명사"
    if base == "stem":
        return f"합성어 (비통사적, 용언 어간+{second})"
    if base == "adv":
        return f"합성어 ({'통사적' if pred else '비통사적'}, 부사+{second})"
    if base == "root":
        return "합성어 (판정 보류)"
    return f"합성어 (통사적, {BASE_NAME[base]}+{second})"


def bracket(node, top=True):
    if not node.children:
        return f"{node.form}({ROLE[node.kind]})"
    body = "+".join(bracket(c, False) for c in node.children)
    return body if top else f"[{body}]"


def shown_pos(node):
    """동음이의어를 합친 품사 목록 가운데 이 자리에서 읽히는 것 하나."""
    order = {"noun": ("명사", "대명사", "수사", "의존 명사"), "det": ("관형사",), "adv": ("부사",),
             "stem": PREDICATES}.get(category(node), ())
    pos = node.pos.split(",")
    return next((p for p in order if p in pos), pos[0])


def label(node):
    if node.children:
        return classify(node)
    name = {"word": f"어근 ({shown_pos(node)})", "stem": f"어근 ({shown_pos(node)} 어간)", "root": "어근",
            "prefix": "접두사", "suffix": "접미사", "ending": "어미", "sai": "사이시옷", "unknown": "?"}
    return name[node.kind]


def tree(node, indent="", last=True, top=True):
    head = "" if top else indent + ("└─ " if last else "├─ ")
    note = f"  ― {node.note}" if node.note else ""
    lines = [f"{head}{node.form}  {label(node)}  [{node.ev}]{note}"]
    child_indent = "" if top else indent + ("   " if last else "│  ")
    for i, child in enumerate(node.children):
        lines += tree(child, child_indent, i == len(node.children) - 1, False)
    return lines


def analyze(word):
    """[(제목, Node 또는 None, 부가 설명 줄들)]"""
    word = re.sub(r"[\s\-^]", "", word)
    found = [e for e in entries(word) if not set(e.pos.split(",")) <= {"조사"}]
    if found:
        groups = {}
        for e in found:
            groups.setdefault((e.split, is_predicate(e), e.pos == "품사 없음"), []).append(e)
        results = []
        for (split, pred, _), group in groups.items():
            wtypes = ", ".join(sorted({e.wtype for e in group}))
            info = [f"품사: {joined_pos(group)} / {wtypes} / 표제어 표기: {split}"]
            for e in group[:3]:
                info.append(f"뜻{' ' + e.num.lstrip('0') if e.num else ''}: {e.defs.split(' / ')[0][:60]}")
            if len(group) > 3:
                info.append(f"(그 밖에 동음이의어 {len(group) - 3}개)")
            etym = next((e.etym for e in group if e.etym), "")
            if etym:
                info.append(f"어원: {etym[:80]}")
            if split.count("-") == 1:
                node = split_node(group, 0)
            else:
                node = Node(word, "word", joined_pos(group), ev="사전", note="단일어 (사전이 더 나누지 않음)")
            node.meta = {"pos": joined_pos(group), "wtype": wtypes, "split": split, "etym": etym,
                         "glosses": [e.defs.split(" / ")[0] for e in group[:3]], "more": max(0, len(group) - 3)}
            results.append(("사전 표제어", node, info))
        return results

    if not all(decompose(c) for c in word):
        return [("분석할 수 없음: 한글 완성형 글자만 입력해 주세요", None, [])]
    if len(word) > MAX_UNKNOWN:
        return [(f"분석할 수 없음: 사전에 없는 말은 {MAX_UNKNOWN}글자까지", None, [])]
    candidates = [(s, n) for s, n in guess(word) if n.children]
    if not candidates:
        return [("사전에 없고, 구조를 추정할 근거도 찾지 못함", None, [])]
    best = candidates[0][0]
    return [(f"사전에 없는 말 — 추정 {i}순위", n, evidence(n))
            for i, (s, n) in enumerate(candidates[:3], 1) if s >= best - 12]


def evidence(node):
    """추정의 근거가 된 사전 통계."""
    lines = []

    def walk(n):
        if not n.children:
            return
        left, right = n.children[0], n.children[-1]
        if (left.kind != "prefix" and right.kind not in ("suffix", "ending", "sai")
                and category(right) == "noun" and count(right.surface, "R")):
            lines.append(f"근거: '{right.surface}'이(가) 뒤에 오는 붙임표 표제어 {count(right.surface, 'R'):,}개")
        if right.has("suffix") and category(left) == "noun" and category(right.children[0]) == "stem":
            suffix = right.children[-1].surface
            whole, ex = template(suffix, "N-[VX]")
            other = template(suffix, "[NV]-X")[0]
            if whole:
                lines.append(f"근거: 명사+용언+-{suffix} 명사 중 '{ex}'식 {whole:,}개, "
                             f"[명사+용언]+-{suffix}식 {other:,}개")
        for c in n.children:
            walk(c)

    walk(node)
    return list(dict.fromkeys(lines))


LEGEND = "[사전] 붙임표 그대로  [용례] 접사 항목의 용례에 실림  [대조] 표제어와 일치  [추정] 규칙과 유추"


def show(word):
    print(f"\n■ {word}")
    for title, node, info in analyze(word):
        print(f"\n  〈{title}〉")
        for line in info:
            print("  " + line)
        if node is None:
            continue
        if node.children:
            print(f"  구조: {bracket(node)}")
            print(f"  판정: {classify(node)}")
            for line in tree(node):
                print("    " + line)
            for alt in node.alts:
                print(f"  다른 가능성: {bracket(alt)}  → {classify(alt)}")
        else:
            print(f"  판정: {node.note or label(node)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not sys.stdin.isatty():  # 파이프 입력은 UTF-8 로 읽는다
        sys.stdin.reconfigure(encoding="utf-8-sig")
    if len(sys.argv) > 1:
        print(LEGEND)
        for word in sys.argv[1:]:
            show(word)
        return
    print(LEGEND)
    print("단어를 기본형으로 입력하세요. 그냥 Enter 를 누르면 끝납니다.")
    while True:
        try:
            word = input("\n단어> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not word:
            break
        show(word)


if __name__ == "__main__":
    main()
