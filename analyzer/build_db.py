"""표준국어대사전 '전체 사전 내려받기' XML(zip)을 검색용 SQLite DB로 바꾼다.

사용법:  python analyzer/build_db.py
작업 폴더의 *_xml_*.zip 중 가장 최근 파일을 읽어 analyzer/stdict.db 를 만든다.
(JSON 파일은 항목과 활용 정보가 빠져 있어 쓰지 않는다.)
"""
import collections
import re
import sqlite3
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "stdict.db"

SCHEMA = """
CREATE TABLE entry(code INTEGER PRIMARY KEY, split TEXT, surface TEXT, num TEXT,
    wtype TEXT, pos TEXT, hanja TEXT, etym TEXT, general INTEGER, defs TEXT);
CREATE TABLE affix(code INTEGER, form TEXT, kind TEXT, label TEXT, hanja TEXT, defs TEXT);
CREATE TABLE affix_example(word TEXT, code INTEGER);
CREATE TABLE conj(form TEXT, code INTEGER);
CREATE TABLE part_count(part TEXT, side TEXT, n INTEGER);
CREATE TABLE attach(suffix TEXT, base TEXT, n INTEGER);
CREATE TABLE template(suffix TEXT, shape TEXT, n INTEGER, example TEXT);
"""
INDEXES = """
CREATE INDEX i_entry ON entry(surface);
CREATE INDEX i_affix ON affix(form, kind);
CREATE INDEX i_example ON affix_example(word);
CREATE INDEX i_conj ON conj(form);
CREATE INDEX i_count ON part_count(part, side);
CREATE INDEX i_attach ON attach(suffix);
CREATE INDEX i_template ON template(suffix);
"""
PREDICATE = ("동사", "형용사")


def text(node, path):
    return (node.findtext(path) or "").strip()


def read_item(item, cur):
    info = item.find("word_info")
    if text(info, "word_unit") != "단어":
        return
    code = int(text(item, "target_code"))
    raw = text(info, "word")
    match = re.match(r"^(.*?)(\d*)$", raw)
    split, num = match.group(1).replace("^", ""), match.group(2)
    pos = [p for p in (text(p, "pos") for p in info.findall("pos_info")) if p]
    hanja = "".join(text(o, "original_language") for o in info.findall("original_language_info"))
    hanja = hanja.replace("-", "").replace("▽", "").replace("^", "")
    senses = list(info.iter("sense_info"))
    defs = [text(s, "definition") for s in senses]
    general = int(any(text(s, "type") == "일반어" for s in senses))

    if "접사" in pos:
        form = split.strip("-")
        kind = "pre" if split.endswith("-") and not split.startswith("-") else "suf"
        cur.execute("INSERT INTO affix VALUES(?,?,?,?,?,?)",
                    (code, form, kind, raw, hanja, " / ".join(defs[:4])))
        for example in info.iter("example"):
            for found in re.findall(r"\{([^}]+)\}", example.text or ""):
                word = re.sub(r"[^가-힣]", "", found)
                cur.execute("INSERT INTO affix_example VALUES(?,?)", (word, code))
        return
    if split.startswith("-") or split.endswith("-"):  # 어미·조사
        return
    cur.execute("INSERT OR REPLACE INTO entry VALUES(?,?,?,?,?,?,?,?,?,?)",
                (code, split, split.replace("-", ""), num, text(info, "word_type"),
                 ",".join(pos), hanja, text(info, "origin"), general, " / ".join(defs[:3])))
    if any(p.endswith(PREDICATE) for p in pos):
        forms = [c.text for c in info.iter("conjugation")] + [c.text for c in info.iter("abbreviation")]
        for form in forms:
            for piece in re.split(r"[^가-힣]+", form or ""):
                if piece:
                    cur.execute("INSERT INTO conj VALUES(?,?)", (piece, code))


def statistics(cur):
    """붙임표 표제어에서 유추에 쓸 통계를 만든다."""
    nouns, stems = set(), set()
    for surface, pos in cur.execute("SELECT surface, pos FROM entry"):
        if "명사" in pos:
            nouns.add(surface)
        if any(p in PREDICATE for p in pos.split(",")) and surface.endswith("다"):
            stems.add(surface[:-1])
    suffixes = {f for (f,) in cur.execute("SELECT DISTINCT form FROM affix WHERE kind='suf'")}

    counts, attach, template, example = (collections.Counter(), collections.Counter(),
                                         collections.Counter(), {})
    rows = cur.execute("SELECT split, pos FROM entry WHERE split LIKE '%-%'").fetchall()
    for split, pos in rows:
        parts = split.split("-")
        if len(parts) != 2:
            continue
        left, right = parts
        counts[(left, "L")] += 1
        counts[(right, "R")] += 1
        if right in suffixes:
            if left in stems:
                attach[(right, "stem")] += 1
            if left in nouns:
                attach[(right, "noun")] += 1
        if "명사" not in pos:
            continue
        # 명사 + 용언 어간 + 접미사 꼴: 사전이 어디를 잘랐는가
        if right in suffixes and left not in nouns:
            for i in range(1, len(left)):
                if left[:i] in nouns and left[i:] in stems:
                    template[(right, "[NV]-X")] += 1
                    example.setdefault((right, "[NV]-X"), split)
                    break
        if left in nouns:
            for i in range(1, len(right)):
                if right[:i] in stems and right[i:] in suffixes:
                    key = (right[i:], "N-[VX]")
                    template[key] += 1
                    example.setdefault(key, split)
                    break
    cur.executemany("INSERT INTO part_count VALUES(?,?,?)", [(p, s, n) for (p, s), n in counts.items()])
    cur.executemany("INSERT INTO attach VALUES(?,?,?)", [(s, b, n) for (s, b), n in attach.items()])
    cur.executemany("INSERT INTO template VALUES(?,?,?,?)",
                    [(s, shape, n, example[(s, shape)]) for (s, shape), n in template.items()])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    zips = sorted(HERE.parent.glob("*_xml_*.zip"))
    if not zips:
        sys.exit("작업 폴더에서 '전체내려받기_..._xml_....zip' 파일을 찾지 못했습니다.")
    source = zips[-1]
    print("읽는 파일:", source.name)
    temp = DB.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    con = sqlite3.connect(temp)
    cur = con.cursor()
    cur.executescript(SCHEMA)
    total = 0
    with zipfile.ZipFile(source) as archive:
        members = [m for m in archive.infolist() if m.filename.endswith(".xml")]
        for i, member in enumerate(members, 1):
            with archive.open(member) as handle:
                for item in ET.parse(handle).getroot().findall("item"):
                    read_item(item, cur)
                    total += 1
            print(f"\r{i}/{len(members)}", end="", flush=True)
    print(f"\n항목 {total:,}개를 읽었습니다. 통계를 만드는 중...")
    cur.executescript(INDEXES)
    statistics(cur)
    con.commit()
    con.close()
    temp.replace(DB)
    print("완료:", DB)


if __name__ == "__main__":
    main()
