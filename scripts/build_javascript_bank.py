#!/usr/bin/env python3
"""把《JavaScript基础第1-5天客观题汇总.md》转换为两个独立的选择题题库。

用法（默认读取 Downloads 下的 md，并写入 quiz-web/data/）:
    python scripts/build_javascript_bank.py [md路径]

产物:
    data/JavaScript基础_选择题_1.json   第一套 35 题（单选 + 多选 + 判断）
    data/JavaScript基础_选择题_2.json   第二套 35 题（单选 + 多选 + 判断）
    data/manifest.json                  追加 JavaScript 独立分类，不改动 Python 题库

拆分原则：每天均衡分到两套，并兼顾多选、判断题分布；两套各 35 题且都覆盖第 1~5 天。
原始 Markdown 中的题干、选项、答案文字均保留，只去掉 Markdown 的代码标记/围栏。
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DEFAULT_MD = Path(r"C:\Users\shen\Downloads\JavaScript基础第1-5天客观题汇总.md")

CATEGORY_ID = "javascript"
CATEGORY_META = {
    "id": CATEGORY_ID,
    "name": "JavaScript基础",
    "hint": "基础选择题 · 复习预测题分题型",
    "badge": "JS",
    "accent": "amber",
}
SETS = [
    ("js_basic_1", "JavaScript基础选择题（一）", "JavaScript基础_选择题_1.json"),
    ("js_basic_2", "JavaScript基础选择题（二）", "JavaScript基础_选择题_2.json"),
]

CHOICE_OPTION_RE = re.compile(r"^- ([A-Z])[.、．]\s*(.*)$")
ANSWER_RE = re.compile(r"^\*\*答案[：:]\s*(.*?)\*\*\s*$")

# 按天均衡分配：先取奇数题给第一套、偶数题给第二套；第 4 天反过来以平衡两套总数。
# 再各交换一对题，使两套的多选题各 3 道、判断题各 1 道。
ASSIGN_OVERRIDES = {
    (1, 2): 1,
    (1, 5): 2,
    (2, 4): 1,
    (2, 9): 2,
}


def plain_inline(text: str) -> str:
    """去掉 Markdown 行内代码反引号，保留代码本身。"""
    return text.replace("`", "")


def render_title(raw_title: str, stem_lines: list[str]) -> str:
    """题干转为纯文本；围栏代码块改成普通多行代码，保留缩进。"""
    rendered = [plain_inline(raw_title.strip())]
    in_code = False
    for raw in stem_lines:
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            if rendered and rendered[-1] != "":
                rendered.append("")
            continue
        if in_code:
            rendered.append(line)
        elif not stripped:
            if rendered and rendered[-1] != "":
                rendered.append("")
        else:
            rendered.append(plain_inline(stripped))
    # 合并多余空行并去掉末尾空行
    compact = []
    for line in rendered:
        if line == "":
            if compact and compact[-1] != "":
                compact.append("")
        else:
            compact.append(line)
    while compact and compact[-1] == "":
        compact.pop()
    return "\n".join(compact)


def suite_for(day_no: int, num: int) -> int:
    key = (day_no, num)
    if key in ASSIGN_OVERRIDES:
        return ASSIGN_OVERRIDES[key]
    if day_no == 4:
        return 1 if num % 2 == 0 else 2
    return 1 if num % 2 == 1 else 2


def parse_source(source: Path):
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    days = []
    day = None
    question = None
    for line in lines:
        if line.startswith("## "):
            day = {"title": line[3:].strip(), "day_no": len(days) + 1, "questions": []}
            days.append(day)
            question = None
        elif line.startswith("### "):
            match = re.match(r"^###\s+(\d+)[.、]\s*(.*)$", line)
            if not match:
                raise SystemExit(f"[FATAL] 无法解析题目标题: {line!r}")
            question = {
                "day_no": day["day_no"],
                "num": int(match.group(1)),
                "raw_title": match.group(2),
                "lines": [],
            }
            day["questions"].append(question)
        elif question is not None:
            question["lines"].append(line)

    if len(days) != 5:
        raise SystemExit(f"[FATAL] 预期 5 天内容，实际解析到 {len(days)} 天")

    parsed = []
    for day in days:
        nums = [q["num"] for q in day["questions"]]
        if nums != list(range(1, len(nums) + 1)):
            raise SystemExit(f"[FATAL] 第{day['day_no']}天题号不连续: {nums}")
        for raw_q in day["questions"]:
            lines_q = raw_q["lines"]
            answer_idx = next((i for i, line in enumerate(lines_q) if ANSWER_RE.match(line.strip())), None)
            if answer_idx is None:
                raise SystemExit(f"[FATAL] 第{day['day_no']}天第{raw_q['num']}题缺答案行")
            answer_text = ANSWER_RE.match(lines_q[answer_idx].strip()).group(1).strip()
            body = lines_q[:answer_idx]
            option_start = None
            for i, line in enumerate(body):
                stripped = line.strip()
                if CHOICE_OPTION_RE.match(stripped) or stripped in ("- 对", "- 错"):
                    option_start = i
                    break
            if option_start is None:
                raise SystemExit(f"[FATAL] 第{day['day_no']}天第{raw_q['num']}题找不到选项")
            title = render_title(raw_q["raw_title"], body[:option_start])
            option_lines = [line.strip() for line in body[option_start:] if line.strip()]
            label = f"第{day['day_no']}天第{raw_q['num']}题"

            if option_lines == ["- 对", "- 错"]:
                if answer_text not in ("对", "错"):
                    raise SystemExit(f"[FATAL] {label} 判断题答案异常: {answer_text!r}")
                q = {
                    "type": "判断题",
                    "title": title,
                    "options": ["对", "错"],
                    "correct_answer": "0" if answer_text == "对" else "1",
                    "full_score": 1,
                }
            else:
                options = []
                for expected_letter, raw_line in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", option_lines):
                    match = CHOICE_OPTION_RE.match(raw_line)
                    if not match:
                        raise SystemExit(f"[FATAL] {label} 选项格式异常: {raw_line!r}")
                    if match.group(1) != expected_letter:
                        raise SystemExit(f"[FATAL] {label} 选项字母不连续: {raw_line!r}")
                    text = plain_inline(match.group(2)).strip()
                    if not text:
                        raise SystemExit(f"[FATAL] {label} 第 {expected_letter} 项为空")
                    options.append(text)
                if len(option_lines) != len(options):
                    raise SystemExit(f"[FATAL] {label} 选项解析不完整")
                letters = [x.strip().upper() for x in re.split(r"[、,，\s]+", answer_text) if x.strip()]
                if not letters or any(len(x) != 1 or not ("A" <= x <= "Z") for x in letters):
                    raise SystemExit(f"[FATAL] {label} 答案格式异常: {answer_text!r}")
                letters = sorted(set(letters), key=lambda x: ord(x))
                if any(ord(x) - 65 >= len(options) for x in letters):
                    raise SystemExit(f"[FATAL] {label} 答案 {answer_text!r} 超出选项数 {len(options)}")
                if len(letters) == 1:
                    letter = letters[0]
                    q = {
                        "type": "单选题",
                        "title": title,
                        "options": options,
                        "correct_answer": f"{letter}. {options[ord(letter) - 65]}",
                        "full_score": 1,
                    }
                else:
                    q = {
                        "type": "多选题",
                        "title": title,
                        "options": options,
                        "correct_answer": ",".join(str(ord(x) - 65) for x in letters),
                        "full_score": 1,
                    }
            parsed.append({
                "day_no": raw_q["day_no"],
                "num": raw_q["num"],
                "suite": suite_for(raw_q["day_no"], raw_q["num"]),
                "question": q,
            })
    return parsed


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_MD
    if not source.exists():
        raise SystemExit(f"[FATAL] 找不到源文件: {source}")
    parsed = parse_source(source)
    if len(parsed) != 70:
        raise SystemExit(f"[FATAL] 预期 70 题，实际 {len(parsed)} 题")

    suites = {1: [], 2: []}
    for item in parsed:
        suites[item["suite"]].append(item)
    for no in (1, 2):
        items = suites[no]
        if len(items) != 35:
            raise SystemExit(f"[FATAL] 第{no}套应为 35 题，实际 {len(items)} 题")
        types = {}
        days = {}
        for item in items:
            t = item["question"]["type"]
            types[t] = types.get(t, 0) + 1
            days[item["day_no"]] = days.get(item["day_no"], 0) + 1
        if types.get("多选题") != 3 or types.get("判断题") != 1:
            raise SystemExit(f"[FATAL] 第{no}套题型分配不均: {types}")
        if set(days) != {1, 2, 3, 4, 5}:
            raise SystemExit(f"[FATAL] 第{no}套未覆盖全部五天: {days}")

    exported_at = datetime.now().strftime("%Y%m%d")
    manifest_path = DATA / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    new_ids = {qid for qid, _, _ in SETS}
    manifest["quizzes"] = [e for e in manifest.get("quizzes", []) if e.get("id") not in new_ids]

    for no, (qid, title, filename) in enumerate(SETS, 1):
        questions = []
        for idx, item in enumerate(suites[no], 1):
            q = {"sort": idx, **item["question"]}
            questions.append(q)
        payload = {
            "title": title,
            "id": qid,
            "exported_at": exported_at,
            "category": CATEGORY_ID,
            "category_name": CATEGORY_META["name"],
            "category_hint": CATEGORY_META["hint"],
            "category_badge": CATEGORY_META["badge"],
            "category_accent": CATEGORY_META["accent"],
            "source": source.name,
            "questions": questions,
        }
        (DATA / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest["quizzes"].append({
            "id": qid,
            "title": title,
            "file": filename,
            "count": len(questions),
            "category": CATEGORY_ID,
        })
        counts = {}
        for q in questions:
            counts[q["type"]] = counts.get(q["type"], 0) + 1
        print(f"{title}: {len(questions)} 题 {counts} -> {filename}")

    categories = [c for c in manifest.get("categories", []) if c.get("id") != CATEGORY_ID]
    categories.append(dict(CATEGORY_META))
    manifest["categories"] = categories
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest: {len(manifest['quizzes'])} 个入口 / {len(categories)} 个分类")
    return 0


if __name__ == "__main__":
    sys.exit(main())
