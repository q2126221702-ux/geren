#!/usr/bin/env python3
"""把《JavaScript 复习预测题（140题）.md》按题型拆成四个独立题库。

用法（默认读取 Downloads 下的 md，并写入 quiz-web/data/）:
    python scripts/build_javascript_review_bank.py [md路径] [--check]

产物（均归属 javascript 分类，不改动原有两套基础选择题和 Python 题库）:
    data/JavaScript复习预测题_单选题.json   40 题
    data/JavaScript复习预测题_多选题.json   40 题
    data/JavaScript复习预测题_判断题.json   30 题
    data/JavaScript复习预测题_填空题.json   30 题
    data/manifest.json                      追加/刷新上述四个入口与 JS 分类信息

源文件结构：前四节按题型给出题目，文末「答案与解析」按题型集中给出答案。
题干、选项、答案保留源文，只去掉 Markdown 反引号并还原 \\_、\\[、\\] 转义。
重复运行只替换本脚本负责的四个入口，其他题库与分类保持不变。
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DEFAULT_MD = Path(r"C:\Users\shen\Downloads\JavaScript 复习预测题（140题）.md")

CATEGORY_ID = "javascript"
CATEGORY_META = {
    "id": CATEGORY_ID,
    "name": "JavaScript基础",
    "hint": "基础选择题 · 复习预测题分题型",
    "badge": "JS",
    "accent": "amber",
}
BANK_SPECS = (
    {
        "type": "单选题",
        "id": "js_review_single",
        "title": "JavaScript复习预测题（单选题）",
        "filename": "JavaScript复习预测题_单选题.json",
        "count": 40,
    },
    {
        "type": "多选题",
        "id": "js_review_multi",
        "title": "JavaScript复习预测题（多选题）",
        "filename": "JavaScript复习预测题_多选题.json",
        "count": 40,
    },
    {
        "type": "判断题",
        "id": "js_review_judge",
        "title": "JavaScript复习预测题（判断题）",
        "filename": "JavaScript复习预测题_判断题.json",
        "count": 30,
    },
    {
        "type": "填空题(客观)",
        "id": "js_review_fill",
        "title": "JavaScript复习预测题（填空题）",
        "filename": "JavaScript复习预测题_填空题.json",
        "count": 30,
    },
)
EXPECTED_COUNTS = {
    "单选题": 40,
    "多选题": 40,
    "判断题": 30,
    "填空题": 30,
}

CHOICE_Q_RE = re.compile(r"^\*\*(\d+)\.\*\*\s*(.+)$")
CHOICE_OPTION_RE = re.compile(r"^([A-Z])[.、．]\s*(.*)$")
SIMPLE_Q_RE = re.compile(r"^(\d+)\.\s+(.+)$")
RANGE_ANSWER_RE = re.compile(r"^(\d+)\s*[–—\-~～]\s*(\d+)\s*[：:]\s*(.+)$")
MARKDOWN_ESCAPE_RE = re.compile(r"""\\([!"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])""")
BLANK_RE = re.compile(r"_{2,}")


def fatal(message: str):
    raise SystemExit(f"[FATAL] {message}")


def plain_inline(text: str) -> str:
    """去掉行内代码反引号，并还原 Markdown 标点转义（保留代码本身）。"""
    return MARKDOWN_ESCAPE_RE.sub(r"\1", text).replace("`", "")


def split_h2_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = None
    for raw in lines:
        if raw.startswith("## "):
            current = raw[3:].strip()
            if current in sections:
                fatal(f"重复的二级标题: {current!r}")
            sections[current] = []
        elif current is not None:
            sections[current].append(raw)
    return sections


def question_section(sections: dict[str, list[str]], label: str, expected: int) -> list[str]:
    matches = [(heading, body) for heading, body in sections.items() if label in heading]
    if len(matches) != 1:
        fatal(f"预期恰好一个「{label}」题目章节，实际 {len(matches)} 个")
    heading, body = matches[0]
    declared = re.search(r"（\s*(\d+)\s*题\s*）", heading)
    if declared and int(declared.group(1)) != expected:
        fatal(f"「{heading}」声明题数与预期 {expected} 不一致")
    return body


def parse_choice_blocks(lines: list[str], label: str) -> list[dict]:
    blocks = []
    current = None
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        match = CHOICE_Q_RE.match(line)
        if match:
            if current is not None:
                blocks.append(current)
            current = {
                "num": int(match.group(1)),
                "raw_title": match.group(2).strip(),
                "option_lines": [],
            }
        elif current is None:
            fatal(f"{label} 题目区开头有无法识别的内容: {line!r}")
        else:
            current["option_lines"].append(line)
    if current is not None:
        blocks.append(current)
    return blocks


def parse_simple_blocks(lines: list[str], label: str) -> list[dict]:
    blocks = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        match = SIMPLE_Q_RE.match(line)
        if not match:
            fatal(f"{label} 有无法识别的题目行: {line!r}")
        blocks.append({"num": int(match.group(1)), "raw_title": match.group(2).strip()})
    return blocks


def split_answer_subsections(lines: list[str]) -> dict[str, list[str]]:
    subsections: dict[str, list[str]] = {}
    current = None
    for raw in lines:
        if raw.startswith("### "):
            current = raw[4:].strip()
            if current in subsections:
                fatal(f"重复的答案小节: {current!r}")
            subsections[current] = []
        elif current is not None:
            subsections[current].append(raw)
        elif raw.strip():
            fatal(f"答案区开头有无法识别的内容: {raw.strip()!r}")
    return subsections


def answer_subsection(subsections: dict[str, list[str]], label: str) -> list[str]:
    if label not in subsections:
        fatal(f"答案区缺少「{label}」小节")
    return subsections[label]


def parse_range_answers(lines: list[str], label: str) -> dict[int, str]:
    """解析「1–10：D B ...」或「1–5：ABC、BC、...」形式的分段答案。"""
    answers: dict[int, str] = {}
    for raw in lines:
        line = raw.strip()
        match = RANGE_ANSWER_RE.match(line)
        if not match:
            continue
        start, end = int(match.group(1)), int(match.group(2))
        text = match.group(3).strip()
        if label == "多选题":
            tokens = [token for token in re.split(r"[、,，\s]+", text) if token]
        else:
            tokens = text.split()
        if end < start or len(tokens) != end - start + 1:
            fatal(f"{label}答案 {start}–{end} 数量不匹配: {text!r}")
        for offset, token in enumerate(tokens):
            num = start + offset
            if num in answers:
                fatal(f"{label}第 {num} 题答案重复出现")
            answers[num] = token
    return answers


def parse_fill_answers(lines: list[str]) -> dict[int, str]:
    answers: dict[int, str] = {}
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        match = SIMPLE_Q_RE.match(line)
        if not match:
            fatal(f"填空题答案行格式异常: {line!r}")
        num = int(match.group(1))
        answer = plain_inline(match.group(2)).strip()
        if not answer:
            fatal(f"填空题第 {num} 题答案为空")
        if num in answers:
            fatal(f"填空题第 {num} 题答案重复出现")
        answers[num] = answer
    return answers


def check_numbering(blocks: list[dict], expected: int, label: str):
    nums = [block["num"] for block in blocks]
    if nums != list(range(1, expected + 1)):
        fatal(f"{label}题号应为 1..{expected}，实际 {nums}")
    if len(blocks) != expected:
        fatal(f"{label}应有 {expected} 题，实际 {len(blocks)} 题")


def check_answer_numbers(answers: dict[int, str], expected: int, label: str):
    if set(answers) != set(range(1, expected + 1)):
        missing = sorted(set(range(1, expected + 1)) - set(answers))
        extra = sorted(set(answers) - set(range(1, expected + 1)))
        fatal(f"{label}答案题号不完整，缺少 {missing}，多出 {extra}")


def build_choice_questions(blocks: list[dict], answers: dict[int, str], qtype: str, expected: int) -> list[dict]:
    check_numbering(blocks, expected, qtype)
    check_answer_numbers(answers, expected, qtype)
    questions = []
    for block in blocks:
        num = block["num"]
        label = f"{qtype}第 {num} 题"
        title = plain_inline(block["raw_title"]).strip()
        if not title:
            fatal(f"{label}题干为空")
        if not block["option_lines"]:
            fatal(f"{label}缺少选项")

        options = []
        seen_letters = []
        for option_line in block["option_lines"]:
            # 源文件多数题把 A~D 写在同一行，用全角空格分隔；第 23 题分行书写。
            for part in option_line.split("　"):
                part = part.strip()
                if not part:
                    continue
                match = CHOICE_OPTION_RE.match(part)
                if not match:
                    fatal(f"{label}选项格式异常: {part!r}")
                letter = match.group(1)
                option_text = plain_inline(match.group(2)).strip()
                if not option_text:
                    fatal(f"{label}选项 {letter} 为空")
                seen_letters.append(letter)
                options.append(option_text)

        expected_letters = [chr(ord("A") + i) for i in range(len(options))]
        if len(options) < 2 or seen_letters != expected_letters:
            fatal(f"{label}选项字母应为连续的 A..，实际 {seen_letters}")

        answer_text = answers[num]
        if qtype == "单选题":
            if not re.fullmatch(r"[A-Z]", answer_text) or answer_text not in expected_letters:
                fatal(f"{label}单选答案 {answer_text!r} 异常")
            letter = answer_text
            questions.append(
                {
                    "type": qtype,
                    "title": title,
                    "options": options,
                    "correct_answer": f"{letter}. {options[ord(letter) - ord('A')]}",
                    "full_score": 1,
                }
            )
        else:
            if not re.fullmatch(r"[A-Z]+", answer_text):
                fatal(f"{label}多选答案 {answer_text!r} 格式异常")
            if len(set(answer_text)) != len(answer_text):
                fatal(f"{label}多选答案 {answer_text!r} 含重复字母")
            letters = sorted(answer_text)
            if len(letters) < 2 or any(letter not in expected_letters for letter in letters):
                fatal(f"{label}多选答案 {answer_text!r} 异常（选项 {expected_letters}）")
            questions.append(
                {
                    "type": qtype,
                    "title": title,
                    "options": options,
                    "correct_answer": ",".join(str(ord(letter) - ord("A")) for letter in letters),
                    "full_score": 1,
                }
            )
    return questions


def build_judge_questions(blocks: list[dict], answers: dict[int, str], expected: int) -> list[dict]:
    check_numbering(blocks, expected, "判断题")
    check_answer_numbers(answers, expected, "判断题")
    questions = []
    for block in blocks:
        num = block["num"]
        answer_text = answers[num]
        if answer_text not in ("√", "×"):
            fatal(f"判断题第 {num} 题答案 {answer_text!r} 异常")
        title = plain_inline(block["raw_title"]).strip()
        if not title:
            fatal(f"判断题第 {num} 题题干为空")
        questions.append(
            {
                "type": "判断题",
                "title": title,
                "options": ["对", "错"],
                "correct_answer": "0" if answer_text == "√" else "1",
                "full_score": 1,
            }
        )
    return questions


def build_fill_questions(blocks: list[dict], answers: dict[int, str], expected: int) -> list[dict]:
    check_numbering(blocks, expected, "填空题")
    check_answer_numbers(answers, expected, "填空题")
    questions = []
    for block in blocks:
        num = block["num"]
        title = plain_inline(block["raw_title"]).strip()
        blanks = BLANK_RE.findall(title)
        if len(blanks) != 1:
            fatal(f"填空题第 {num} 题应恰好有一个空格，实际 {len(blanks)} 个: {title!r}")
        if not title:
            fatal(f"填空题第 {num} 题题干为空")
        questions.append(
            {
                "type": "填空题(客观)",
                "title": title,
                "options": [""],
                "correct_answer": answers[num],
                "full_score": 1,
            }
        )
    return questions


def parse_source(source: Path) -> dict[str, list[dict]]:
    if not source.exists():
        fatal(f"找不到源文件: {source}")
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    sections = split_h2_sections(lines)
    choice_headings = [h for h in sections if "单选题" in h or "多选题" in h]
    if len(choice_headings) != 2:
        fatal(f"预期单选、多选两个题目章节，实际 {choice_headings}")
    single_heading = next(h for h in choice_headings if "单选题" in h)
    multi_heading = next(h for h in choice_headings if "多选题" in h)

    for heading in (single_heading, multi_heading):
        declared = re.search(r"（\s*(\d+)\s*题\s*）", heading)
        expected = EXPECTED_COUNTS["单选题"] if "单选题" in heading else EXPECTED_COUNTS["多选题"]
        if declared and int(declared.group(1)) != expected:
            fatal(f"「{heading}」声明题数与预期 {expected} 不一致")

    single_blocks = parse_choice_blocks(sections[single_heading], "单选题")
    multi_blocks = parse_choice_blocks(sections[multi_heading], "多选题")
    judge_blocks = parse_simple_blocks(question_section(sections, "判断题", EXPECTED_COUNTS["判断题"]), "判断题")
    fill_blocks = parse_simple_blocks(question_section(sections, "填空题", EXPECTED_COUNTS["填空题"]), "填空题")

    answer_key = next((heading for heading in sections if "答案与解析" in heading), None)
    if answer_key is None:
        fatal("找不到「答案与解析」章节")
    subsections = split_answer_subsections(sections[answer_key])
    single_answers = parse_range_answers(answer_subsection(subsections, "单选题"), "单选题")
    multi_answers = parse_range_answers(answer_subsection(subsections, "多选题"), "多选题")
    judge_answers = parse_range_answers(answer_subsection(subsections, "判断题"), "判断题")
    fill_answers = parse_fill_answers(answer_subsection(subsections, "填空题"))

    result = {
        "单选题": build_choice_questions(single_blocks, single_answers, "单选题", EXPECTED_COUNTS["单选题"]),
        "多选题": build_choice_questions(multi_blocks, multi_answers, "多选题", EXPECTED_COUNTS["多选题"]),
        "判断题": build_judge_questions(judge_blocks, judge_answers, EXPECTED_COUNTS["判断题"]),
        "填空题(客观)": build_fill_questions(fill_blocks, fill_answers, EXPECTED_COUNTS["填空题"]),
    }
    total = sum(len(questions) for questions in result.values())
    if total != 140:
        fatal(f"预期总题数 140，实际 {total}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="按题型拆分 JavaScript 复习预测题并写入题库")
    parser.add_argument("source", nargs="?", default=str(DEFAULT_MD), help="源 Markdown 路径")
    parser.add_argument("--check", action="store_true", help="只解析并校验源文件，不写 JSON/manifest")
    args = parser.parse_args()
    source = Path(args.source)
    questions_by_type = parse_source(source)

    for spec in BANK_SPECS:
        questions = questions_by_type[spec["type"]]
        print(f"{spec['title']}: {len(questions)} 题 -> {spec['filename']}")
    print(f"合计 {sum(len(q) for q in questions_by_type.values())} 题，解析校验通过")
    if args.check:
        return 0

    manifest_path = DATA / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    new_ids = {spec["id"] for spec in BANK_SPECS}
    other_entries = [entry for entry in manifest.get("quizzes", []) if entry.get("id") not in new_ids]
    other_ids = {entry.get("id") for entry in other_entries}
    other_files = set()
    for entry in other_entries:
        if entry.get("file"):
            other_files.add(entry["file"])
        other_files.update(entry.get("variants") or [])
    collision = new_ids & other_ids
    if collision:
        fatal(f"新入口 id 与其他题库冲突: {sorted(collision)}")
    file_collision = {spec["filename"] for spec in BANK_SPECS} & other_files
    if file_collision:
        fatal(f"新题库文件名已被其他入口使用: {sorted(file_collision)}")

    exported_at = datetime.now().strftime("%Y%m%d")
    new_payloads = []
    new_entries = []
    for spec in BANK_SPECS:
        questions = [{"sort": idx, **question} for idx, question in enumerate(questions_by_type[spec["type"]], 1)]
        payload = {
            "title": spec["title"],
            "id": spec["id"],
            "exported_at": exported_at,
            "category": CATEGORY_ID,
            "category_name": CATEGORY_META["name"],
            "category_hint": CATEGORY_META["hint"],
            "category_badge": CATEGORY_META["badge"],
            "category_accent": CATEGORY_META["accent"],
            "source": source.name,
            "questions": questions,
        }
        new_payloads.append((spec["filename"], payload))
        new_entries.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "file": spec["filename"],
                "count": len(questions),
                "category": CATEGORY_ID,
            }
        )

    categories = list(manifest.get("categories", []))
    for idx, category in enumerate(categories):
        if category.get("id") == CATEGORY_ID:
            categories[idx] = {**category, **CATEGORY_META}
            break
    else:
        categories.append(dict(CATEGORY_META))
    manifest["quizzes"] = other_entries + new_entries
    manifest["categories"] = categories

    for filename, payload in new_payloads:
        (DATA / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest: {len(manifest['quizzes'])} 个入口 / {len(categories)} 个分类")
    return 0


if __name__ == "__main__":
    sys.exit(main())
