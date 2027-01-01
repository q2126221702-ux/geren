#!/usr/bin/env python3
"""通用题库导入器：扫描 data/*.json，生成 manifest.json 并做结构校验。

用法：
    python scripts/import_generic.py            # 扫描 + 生成 manifest.json
    python scripts/import_generic.py --check    # 只校验，不写文件
    python scripts/import_generic.py --dry-run  # 打印将要生成的 manifest

约定（app.js 的真实约束，改代码前必须遵守）：
  1. 题库文件必须是 data/ 下的**扁平文件名**，不能放子目录 ——
     app.js 用 `data/${encodeURIComponent(file)}` 加载，斜杠会被编码成 %2F 导致 404。
  2. manifest entry 字段：id / title / file / count，可选 kind、variants。
       kind = "flashcard"  -> 文件顶层用 "cards"（单词速记）
       kind = "exam_pack"  -> 多套同结构试卷，variants 列出全部文件名
     其余一律按普通题库处理（读 "questions"）。
  3. id 决定首页分类：只有列在 js/quiz-meta.js 的 INDUSTRIAL_QUIZ_IDS 里才进
     “工业以太网”入口，其它一律算“英语”。英语入口还会按文件名/id 再分组，
     不匹配任何分组的题不会显示（见文件末尾的警告）。
  4. 想让 id 稳定：在题库 JSON 顶层加 "id": "your_id"，本脚本优先采用。
"""
import argparse
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
META = Path(__file__).parent.parent / "js" / "quiz-meta.js"

LETTER_SUFFIX = re.compile(r"^(?P<base>.+)_(?P<letter>[A-Z])$")
BAD_NAME = re.compile(r"[\\/:*?\"<>|]")


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"[FATAL] 无法解析 {path.name}: {exc}")


def read_industrial_ids() -> set:
    """从 quiz-meta.js 读取 INDUSTRIAL_QUIZ_IDS，用于预先判断分类。"""
    if not META.exists():
        return set()
    text = META.read_text(encoding="utf-8", errors="replace")
    block = re.search(r"INDUSTRIAL_QUIZ_IDS\s*=\s*new Set\(\[(.*?)\]\)", text, re.S)
    if not block:
        return set()
    return {a or b for a, b in re.findall(r"'([^']+)'|\"([^\"]+)\"", block.group(1))}


def is_english_grouped(entry: dict) -> str:
    """复刻 app.js renderEnglishQuizSections 的四条硬编码分组规则。"""
    file = entry["file"]
    qid = entry["id"]
    if entry.get("kind") == "flashcard":
        return "单词速记"
    if "翻译题" in file:
        return "单元翻译"
    if "grammar" in qid:
        return "语法选择"
    if qid.endswith("_iwords"):
        return "词汇填空"
    return ""


def register_category(cat_names: dict, cid: str, data: dict) -> None:
    """把题库里声明的分类登记到 manifest.categories。

    同一分类可能由多个题库文件声明，后出现的文件若带了更完整的展示信息
    （category_name / hint / badge / accent），用它补齐先前的占位值。
    """
    name = str(data.get("category_name") or "").strip()
    hint = str(data.get("category_hint") or "").strip()
    badge = str(data.get("category_badge") or "").strip()
    accent = str(data.get("category_accent") or "").strip()
    cur = cat_names.get(cid)
    if cur is None:
        cur = {"id": cid, "name": name or cid, "hint": hint, "badge": badge or cid[:4]}
        if accent:
            cur["accent"] = accent
        cat_names[cid] = cur
        return
    if name and str(cur.get("name") or cid) == cid:
        cur["name"] = name
    if hint and not cur.get("hint"):
        cur["hint"] = hint
    if badge and str(cur.get("badge") or "") == cid[:4]:
        cur["badge"] = badge
    if accent and not cur.get("accent"):
        cur["accent"] = accent


def slug_from_file(stem: str) -> str:
    """没有显式 id 时的兜底：ASCII 化，避免中文 id 影响 localStorage 键的可读性。

    纯中文文件名去掉中文后可能只剩时间戳或空串，这种视为无效，由调用方另取占位 id。
    """
    s = re.sub(r"_\d{8}_\d{6}$", "", stem)          # 去掉导出时间戳
    s = re.sub(r"[^0-9A-Za-z]+", "_", s).strip("_").lower()
    if len(s) < 3 or s.isdigit():
        return ""
    return s


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验，不写 manifest")
    ap.add_argument("--dry-run", action="store_true", help="打印 manifest，不写文件")
    args = ap.parse_args()

    if not DATA.is_dir():
        print(f"[FATAL] 找不到题库目录: {DATA}")
        return 1

    files = sorted(p for p in DATA.glob("*.json") if p.name != "manifest.json")
    if not files:
        print("[FATAL] data/ 下没有题库 json")
        return 1

    issues = []
    warnings = []
    entries = []
    by_stem = {}

    # 复用已有 manifest 的 id / title / kind：id 决定错题集与进度归属，必须保持不变
    prev = {}
    cat_names = {}
    prev_path = DATA / "manifest.json"
    if prev_path.exists():
        try:
            prev_manifest = json.loads(prev_path.read_text(encoding="utf-8"))
            for e in prev_manifest.get("quizzes", []):
                for fn in [e.get("file")] + list(e.get("variants") or []):
                    if fn:
                        prev[fn] = e
            for c in prev_manifest.get("categories") or []:
                if isinstance(c, dict) and c.get("id"):
                    cat_names[str(c["id"])] = dict(c)
        except Exception as exc:
            warnings.append(f"旧 manifest.json 解析失败，本次全部按新文件推断 id：{exc}")

    # 第一遍：读入并收集 exam_pack 组
    for p in files:
        if BAD_NAME.search(p.name):
            issues.append(f"{p.name}: 文件名含非法字符（不能有 \\ / : * ? \" < > |）")
        data = load_json(p)
        by_stem[p.stem] = data
        m = LETTER_SUFFIX.match(p.stem)
        if m:
            by_stem.setdefault("__packs__", {}).setdefault(m.group("base"), []).append(
                (m.group("letter"), p.name)
            )

    packs = {}
    for base, items in (by_stem.get("__packs__") or {}).items():
        if len(items) >= 2:
            variants = [name for _, name in sorted(items)]
            packs[base] = variants

    used_ids = {}
    pack_done = set()

    for p in files:
        data = by_stem[p.stem]
        stem = p.stem
        m = LETTER_SUFFIX.match(stem)
        pack_base = m.group("base") if m and m.group("base") in packs else None

        if pack_base:
            if pack_base in pack_done:
                continue
            pack_done.add(pack_base)
            variants = packs[pack_base]
            first = by_stem[variants[0][:-5]]
            seed = prev.get(variants[0]) or {}
            qid = seed.get("id") or first.get("id") or slug_from_file(pack_base) or f"exam_pack_{len(entries) + 1}"
            title = seed.get("title") or first.get("title") or pack_base
            # 首套文件标题常带 “(A)”，整包标题要去掉，否则首页会显示成「期末卷 (A)」
            title = re.sub(r"\s*[（(]\s*[A-Z]\s*[)）]\s*$", "", str(title)).strip() or pack_base
            entry = {
                "id": qid,
                "title": title,
                "file": variants[0],
                "count": len(first.get("questions", [])),
                "kind": "exam_pack",
                "variants": variants,
            }
            cid = str(first.get("category") or seed.get("category") or "").strip()
            if cid:
                entry["category"] = cid
                register_category(cat_names, cid, first)
            # 校验：每套题数一致
            for v in variants[1:]:
                vd = by_stem[v[:-5]]
                if len(vd.get("questions", [])) != entry["count"]:
                    issues.append(f"{v}: 题数 {len(vd.get('questions', []))} 与 {variants[0]} 的 {entry['count']} 不一致")
            entries.append(entry)
            used_ids[qid] = entry
            continue

        is_cards = isinstance(data.get("cards"), list)
        qlist = data.get("cards") if is_cards else data.get("questions", [])
        if not isinstance(qlist, list) or not qlist:
            issues.append(f"{p.name}: 没有 questions / cards 数组，或为空")
            continue

        seed = prev.get(p.name) or {}
        qid = seed.get("id") or data.get("id") or slug_from_file(stem) or f"quiz_{len(entries) + 1}"
        title = seed.get("title") or data.get("title") or stem
        if not seed and not data.get("id"):
            warnings.append(
                f"{p.name}: 新文件没写顶层 \"id\"，本次用 '{qid}' 兜底；"
                f"建议在 JSON 里写死 id，否则以后改文件名会丢错题集/进度"
            )
        is_cards = isinstance(data.get("cards"), list)
        if seed.get("kind"):
            kind = seed["kind"]
        elif is_cards or data.get("quiz_type") == "vocab_flashcard":
            kind = "flashcard"
        else:
            kind = None
        if kind == "flashcard":
            entry = {"id": qid, "title": title, "file": p.name, "count": len(qlist), "kind": "flashcard"}
        else:
            entry = {"id": qid, "title": title, "file": p.name, "count": len(qlist)}
        cid = str(data.get("category") or seed.get("category") or "").strip()
        if cid:
            entry["category"] = cid
            register_category(cat_names, cid, data)
        if qid in used_ids:
            issues.append(f"{p.name}: id '{qid}' 与 {used_ids[qid]['file']} 重复（同一 id 会互相覆盖进度/错题）")
        used_ids[qid] = entry
        entries.append(entry)

        # 逐题校验
        if not is_cards:
            for q in qlist:
                sort = q.get("sort", "?")
                qtype = q.get("type", "")
                if not q.get("title"):
                    issues.append(f"{p.name} 第{sort}题: 缺 title")
                if qtype == "单选题":
                    ca = str(q.get("correct_answer", ""))
                    opts = [str(o) for o in (q.get("options") or [])]
                    mm = re.match(r"^([A-Z])[.．、]\s*(.+)$", ca)
                    if not mm:
                        issues.append(f"{p.name} 第{sort}题: 单选答案须写成 'A. 选项文本'，当前 {ca!r}")
                    elif len(opts) < 2:
                        issues.append(f"{p.name} 第{sort}题: 选项少于 2 个")
                    else:
                        idx = ord(mm.group(1)) - ord("A")
                        if idx >= len(opts):
                            issues.append(f"{p.name} 第{sort}题: 答案字母 {mm.group(1)} 超出选项数 {len(opts)}")
                        elif mm.group(2).strip() != opts[idx].strip():
                            issues.append(f"{p.name} 第{sort}题: 答案文本与第 {idx + 1} 个选项不一致")
                elif qtype == "多选题":
                    opts = q.get("options") or []
                    if len(opts) < 2:
                        issues.append(f"{p.name} 第{sort}题: 选项少于 2 个")
                    ca = q.get("correct_answer")
                    raw = ca if isinstance(ca, list) else str(ca or "").strip()
                    tokens = [str(x).strip() for x in raw] if isinstance(raw, list) else \
                        [t for t in re.split(r"[,，\s]+", raw) if t]
                    if not tokens:
                        issues.append(f"{p.name} 第{sort}题: 多选题缺正确答案")
                    else:
                        bad = []
                        for t in tokens:
                            if re.fullmatch(r"[A-Z]", t, re.I):
                                bad.append(t) if ord(t.upper()) - ord("A") >= len(opts) else None
                            elif re.fullmatch(r"\d+", t):
                                bad.append(t) if int(t) >= len(opts) else None
                            else:
                                bad.append(t)
                        if bad:
                            issues.append(
                                f"{p.name} 第{sort}题: 多选答案 {raw!r} 含无法解析/越界的项 {bad} "
                                f"（应写 0,1,2 这样的下标串，或 A,B / [\"A\",\"B\"]）"
                            )
                elif qtype in ("判断题", "填空题") or "填空" in str(qtype):
                    if not q.get("correct_answer"):
                        issues.append(f"{p.name} 第{sort}题: 缺 correct_answer")
                elif qtype == "问答题":
                    if not q.get("correct_answer"):
                        issues.append(f"{p.name} 第{sort}题: 问答题缺参考答案")
                elif qtype:
                    warnings.append(f"{p.name} 第{sort}题: 未知题型 {qtype!r}（前端只认 单选/多选/判断/填空/问答）")

    industrial = read_industrial_ids()
    used_cats = {e.get("category") for e in entries if e.get("category")}
    manifest = {"quizzes": entries}
    if cat_names:
        declared = [c for cid, c in cat_names.items() if cid in used_cats]
        if declared:
            manifest["categories"] = declared

    # 分类预判
    print("=" * 64)
    print(f"扫描到 {len(entries)} 个题库条目（文件 {len(files)} 个）")
    for e in entries:
        cid = e.get("category")
        if cid:
            where = cat_names.get(cid, {}).get("name") or cid
        elif e["id"] in industrial:
            where = "工业以太网"
        else:
            grp = is_english_grouped(e)
            where = f"英语/{grp or '其他题库'}"
        kind = e.get("kind", "quiz")
        print(f"  {e['id']:<22} {e['count']:>4} 题  {kind:<10} → {where}")

    print("=" * 64)
    if warnings:
        print("提示：")
        for w in warnings:
            print("  ·", w)
    if issues:
        print("问题：")
        for i in issues:
            print("  ✗", i)
    else:
        print("✓ 结构校验通过")

    if args.check or issues:
        if issues:
            print("\n未写入 manifest.json")
            return 1
        return 0

    if args.dry_run:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0

    (DATA / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\n✓ 已写入 {DATA / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
