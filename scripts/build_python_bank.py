#!/usr/bin/env python3
"""把《Python程序设计题库手册_答案.docx》转换为 quiz-web 的 JSON 题库。

用法（默认读取 Downloads 下手册并写入 quiz-web/data/）:
    python scripts/build_python_bank.py [docx路径]

产物:
    data/Python程序设计综合试卷_A..E.json   5 套综合试卷（每套 103 题）
        = 单选 40 + 多选 20 + 判断 20 + 填空 20 + 简答 2 + 综合设计 1
    data/Python程序设计_单项选择题_1..4.json  （各 50 题）
    data/Python程序设计_多项选择题_1..2.json  （各 50 题）
    data/Python程序设计_判断题_1..2.json      （各 50 题）
    data/Python程序设计_填空题_1..2.json      （各 50 题）
    data/Python程序设计_简答题.json            （10 题）
    data/Python程序设计_综合程序设计题.json    （5 题）
    data/manifest.json                        （category = python）

注意：运行前先清空 data/ 下旧题库（manifest.json 会被覆盖）。
"""
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from docx import Document

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DEFAULT_DOCX = Path(r"C:\Users\shen\Downloads\Python程序设计题库手册_答案.docx")
POSTFIX_DATE = datetime.now().strftime("%Y%m%d")

SECTION_TITLES = ["单项选择题", "多项选择题", "判断题", "简答题", "填空题", "综合程序设计题"]

# 填空题答案（原文档把答案直接写在句子里，这里逐题标注要挖空的部分）
# 值：(答案, 替换位置)  替换位置 "first"/"last" 仅当答案在句中出现多次时需要
FILL_ANSWERS = {
    1: (".py", None), 2: ("#", None), 3: ("单引号'''或双引号", None), 4: ("\\", None),
    5: ("keyword", None), 6: ("模块", None), 7: ("4个空格", None), 8: ("字母或下划线", None),
    9: ("整型、浮点型和复数", None), 10: ("0x", None), 11: ("True和False", None),
    12: ("\\n", None), 13: ("r", None), 14: ("0", None), 15: ("8", None), 16: ("1", None),
    17: ("-11", None), 18: ("5", "last"), 19: ("in", None), 20: ("[-5,256]", None),
    21: ("int()", None), 22: ("空格", None), 23: ("1", "last"), 24: ("2", "last"),
    25: ("True", None), 26: ("顺序结构、分支结构和循环结构", None), 27: ("else if", None),
    28: ("else", "last"), 29: ("0", None), 30: ("死循环", None), 31: ("2,5,8", None),
    32: ("start、stop 和step", None), 33: ("break", None), 34: ("continue", None),
    35: ("else", None), 36: ("True", None), 37: ("4", None), 38: ("if", None),
    39: ("if", "first"), 40: ("True", None), 41: ("0", None), 42: ("n", "last"),
    43: ("1", None), 44: ("s[::-1]", None), 45: ("异常", None), 46: ("count()", None),
    47: ("replace()", None), 48: ("2", None), 49: ("a-b-c", None), 50: ("['a','b','c']", None),
    51: ("extend()", None), 52: ("insert()", None), 53: ("remove()", None), 54: ("sort()", None),
    55: ("不可变类型（可哈希）", None), 56: ("set()", None), 57: ("items()", None),
    58: ("不可变序列", None), 59: ("交集", None), 60: ("def", None), 61: ("None", None),
    62: ("元组", None), 63: ("右端", None), 64: ("*", "first"), 65: ("global", None),
    66: ("nonlocal", None), 67: ("递归", None), 68: ("嵌套定义", None), 69: ("math.sqrt()", None),
    70: ("sqrt()", None), 71: ("if __name__ == '__main__':", None), 72: ("包", "last"),
    73: ("绘图库", None), 74: ("关键字参数", None), 75: ("class", None), 76: ("self", None),
    77: ("实例", None), 78: ("open()", None), 79: ("w", None), 80: ("a", None),
    81: ("write()", None), 82: ("read()", None), 83: ("readlines()", None), 84: ("tell()", None),
    85: ("with", None), 86: ("列表", None), 87: ("语法错误和异常", None),
    88: ("内置异常和自定义异常", None), 89: ("NameError", None), 90: ("IndexError", None),
    91: ("try-except", None), 92: ("finally", None), 93: ("raise", None), 94: ("assert", None),
    95: ("plt.plot()", None), 96: ("plt.bar()", None), 97: ("font.sans-serif", None),
    98: ("负号", None), 99: ("饼图", None), 100: ("heatmap()", None),
}

# 答案勘误（原 docx 手册笔误，已与题库/课件核对）
SINGLE_ANSWER_FIXES = {
    136: "A",  # 任意多个位置参数 -> *
    137: "B",  # 任意多个关键字参数 -> **
    139: "B",  # global 声明时不能同时赋值
}
JUDGE_FLAG_FIXES = {
    83: "√",   # seek(offset, 2) 表示从文件末尾开始
    88: "×",   # 字典键不存在抛 KeyError，不是 IndexError
}

# 简答题标准答案（按老师/用户口径精简为便于背诵的要点，覆盖 docx 原文）
SHORT_ANSWER_FIXES = {
    1: "开发流程：需求分析 → 算法设计 → 编写程序 → 运行调试 → 编写文档。",
    2: "/、//、%：普通除法得浮点数 7/2=3.5；整除向下取整 7//2=3；取余 7%2=1。",
    3: "input()：返回字符串，可带提示文字；做运算前用 int() 或 float() 转换。",
    4: "break 与 continue：break 终止整个循环；continue 只结束本次，进入下一次。",
    5: "append、extend、insert：末尾加一个整体元素；末尾展开添加多个元素；在指定位置插入。",
    6: "d[key] 与 get()：键不存在时，前者抛 KeyError，后者返回 None 或指定的默认值。",
    7: "参数概念：形参是定义时的变量，实参是调用时传的值；位置参数按顺序对应，关键字参数按参数名对应。",
    8: "三种导入：import 模块（用 模块名.函数名）；from 模块 import 函数（直接用函数名）；from 模块 import *（全部导入，易命名冲突）。",
    9: "with 语句：离开代码块自动关闭文件；格式 with open('文件名','r',encoding='utf-8') as f:。",
    10: "常见异常：ZeroDivisionError 除数为 0；NameError 变量未定义；TypeError 类型不匹配；ValueError 值不合适；IndexError 下标越界；KeyError 键不存在。",
}


def load_paragraphs(docx_path: Path):
    doc = Document(str(docx_path))
    return [p.text for p in doc.paragraphs]


def find_sections(paras):
    heads, counts = {}, {}
    for i, raw in enumerate(paras):
        s = raw.strip()
        m = re.match(r"^[一二三四五六]、(.+?)（共(\d+)题）", s)
        if m:
            heads[m.group(1)] = i
            counts[m.group(1)] = int(m.group(2))
    missing = [t for t in SECTION_TITLES if t not in heads]
    if missing:
        raise SystemExit(f"[FATAL] 文档缺少章节: {missing}")
    return heads, counts


def parse_choice(paras, start: int, end: int, expect_single: bool):
    stripped = [p.strip() for p in paras]
    qre = re.compile(r"^(\d+)、([\s\S]+)$")
    marker_re = re.compile(r"（([A-D]+)）")
    opt_re = re.compile(r"^([A-D])[.．、]\s*(.*)$")
    result = []
    i = start
    while i < end:
        s = stripped[i]
        if not s:
            i += 1
            continue
        m = qre.match(s)
        if not m:
            raise SystemExit(f"[FATAL] 选择题解析失败，段落 {i}: {s[:80]!r}")
        num = int(m.group(1))
        body = m.group(2)
        markers = marker_re.findall(body)
        if len(markers) != 1:
            raise SystemExit(f"[FATAL] 第{num}题答案标记异常: {markers}")
        ans = markers[0]
        if expect_single:
            ans = SINGLE_ANSWER_FIXES.get(num, ans)
        if expect_single and len(ans) != 1:
            raise SystemExit(f"[FATAL] 单选题第{num}题答案为 {ans}")
        if not expect_single and len(ans) < 2:
            raise SystemExit(f"[FATAL] 多选题第{num}题答案为 {ans}")
        stem = marker_re.sub("（ ）", body, count=1).strip()
        opts, j = [], i + 1
        while j < end and len(opts) < 4:
            ss = stripped[j]
            if not ss:
                j += 1
                continue
            om = opt_re.match(ss)
            if not om:
                raise SystemExit(f"[FATAL] 第{num}题选项解析失败，段落 {j}: {ss[:80]!r}")
            opts.append(om.group(2).strip())
            j += 1
        if len(opts) != 4:
            raise SystemExit(f"[FATAL] 第{num}题选项数不是4: {len(opts)}")
        if expect_single:
            letter = ans
            idx = "ABCD".index(letter)
            correct = f"{letter}. {opts[idx]}"
        else:
            idxs = sorted({"ABCD".index(ch) for ch in ans if ch in "ABCD"})
            if len(idxs) != len(ans):
                raise SystemExit(f"[FATAL] 多选题第{num}题答案非法: {ans}")
            correct = ",".join(str(x) for x in idxs)
        result.append(
            {
                "num": num,
                "title": stem,
                "options": opts,
                "correct_answer": correct,
                "type": "单选题" if expect_single else "多选题",
            }
        )
        i = j
    return result


def parse_judge(paras, start: int, end: int):
    jre = re.compile(r"^(\d+)、([\s\S]+)（(√|×)）$")
    result = []
    for i in range(start, end):
        s = paras[i].strip()
        if not s or "正确的打" in s:
            continue
        m = jre.match(s)
        if not m:
            raise SystemExit(f"[FATAL] 判断题解析失败，段落 {i}: {s[:80]!r}")
        num, stem, flag = int(m.group(1)), m.group(2).strip(), m.group(3)
        flag = JUDGE_FLAG_FIXES.get(num, flag)
        result.append(
            {
                "num": num,
                "title": stem,
                "options": ["正确", "错误"],
                "correct_answer": "0" if flag == "√" else "1",
                "type": "判断题",
            }
        )
    return result


def parse_short(paras, start: int, end: int):
    lines = [p.strip() for p in paras[start:end] if p.strip()]
    result = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\d+)、(.+)$", lines[i])
        if not m:
            raise SystemExit(f"[FATAL] 简答题解析失败: {lines[i][:80]!r}")
        if i + 1 >= len(lines) or not lines[i + 1].startswith("答："):
            raise SystemExit(f"[FATAL] 简答题第{m.group(1)}题缺答案行")
        num = int(m.group(1))
        result.append(
            {
                "num": num,
                "title": m.group(2).strip(),
                "options": [],
                "correct_answer": SHORT_ANSWER_FIXES.get(num, lines[i + 1][2:].strip()),
                "type": "问答题",
            }
        )
        i += 2
    return result


def parse_fill(paras, start: int, end: int):
    result = []
    for i in range(start, end):
        s = paras[i].strip()
        if not s:
            continue
        m = re.match(r"^(\d+)、(.+)$", s)
        if not m:
            raise SystemExit(f"[FATAL] 填空题解析失败，段落 {i}: {s[:80]!r}")
        num, sent = int(m.group(1)), m.group(2)
        ans, mode = FILL_ANSWERS.get(num, (None, None))
        if not ans:
            raise SystemExit(f"[FATAL] 填空题第{num}题没有配置答案")
        cnt = sent.count(ans)
        if cnt == 0:
            raise SystemExit(f"[FATAL] 填空题第{num}题找不到答案 {ans!r} 于 {sent!r}")
        pos = sent.find(ans) if mode == "first" else sent.rfind(ans)
        title = sent[:pos] + "____" + sent[pos + len(ans):]
        if not title.endswith("。"):
            title += "。"
        result.append(
            {
                "num": num,
                "title": title,
                "options": [""],
                "correct_answer": ans,
                "type": "填空题(客观)",
            }
        )
    return result


def parse_comprehensive(paras, start: int):
    indices = [
        i for i in range(start, len(paras)) if re.match(r"^综合题[一二三四五六七八九十]", paras[i].strip())
    ]
    indices.append(len(paras))
    result = []
    for k in range(len(indices) - 1):
        head = paras[indices[k]].strip()
        prompt_lines, answers = [], []
        for j in range(indices[k], indices[k + 1]):
            raw = paras[j]
            if not raw.strip():
                continue
            if raw.strip().startswith("答案：") or raw.strip().startswith("答案:"):
                ans = re.sub(r"^答案[:：]\s*", "", raw.lstrip("\u3000"), count=1).strip()
                answers.append(ans)
            else:
                for line in raw.splitlines():
                    t = line.lstrip("\u3000").rstrip()
                    if t and not t.startswith("六、综合程序设计题"):
                        prompt_lines.append(t)
        title = "\n".join(prompt_lines).strip()
        ref = "\n\n".join(f"【{i + 1}】{a}" for i, a in enumerate(answers))
        if k == 4:
            # 综合题五第(2)小题代码为 plt.____(x, y)，空白处应填 bar
            ref = ref.replace("【4】plt.bar(x, y)", "【4】bar")
        result.append(
            {
                "num": k + 1,
                "title": title,
                "options": [],
                "correct_answer": ref,
                "type": "问答题",
            }
        )
        if "答案：" in title:
            raise SystemExit(f"[FATAL] 综合题{k+1}题干中仍包含答案")
    return result


def to_question(q: dict, sort: int):
    full_score = 0 if q["type"] == "问答题" else 1
    return {
        "sort": sort,
        "type": q["type"],
        "title": q["title"],
        "options": q["options"],
        "correct_answer": q["correct_answer"],
        "full_score": full_score,
    }


def write_quiz(filename: str, title: str, questions: list, meta=None):
    payload = {
        "title": title,
        "exported_at": POSTFIX_DATE,
        "category": "python",
        "questions": [to_question(q, i + 1) for i, q in enumerate(questions)],
    }
    if meta:
        payload["meta"] = meta
    (DATA / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    docx_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DOCX
    if not docx_path.exists():
        raise SystemExit(f"[FATAL] 找不到 {docx_path}")
    if not DATA.is_dir():
        raise SystemExit(f"[FATAL] 找不到 {DATA}")

    paras = load_paragraphs(docx_path)
    heads, counts = find_sections(paras)
    order = SECTION_TITLES

    single = parse_choice(paras, heads[order[0]] + 1, heads[order[1]], True)
    multi = parse_choice(paras, heads[order[1]] + 1, heads[order[2]], False)
    judge = parse_judge(paras, heads[order[2]] + 1, heads[order[3]])
    short = parse_short(paras, heads[order[3]] + 1, heads[order[4]])
    fill = parse_fill(paras, heads[order[4]] + 1, heads[order[5]])
    comp = parse_comprehensive(paras, heads[order[5]] + 1)

    actual = {
        "单项选择题": len(single), "多项选择题": len(multi), "判断题": len(judge),
        "简答题": len(short), "填空题": len(fill), "综合程序设计题": len(comp),
    }
    for name, n in counts.items():
        if actual.get(name) != n:
            raise SystemExit(f"[FATAL] {name} 题数不符: 文档称 {n}, 实际解析 {actual.get(name)}")

    # 校验编号连续
    for label, arr in [("单选", single), ("多选", multi), ("判断", judge), ("简答", short), ("填空", fill), ("综合", comp)]:
        nums = [q["num"] for q in arr]
        if nums != list(range(1, len(arr) + 1)):
            raise SystemExit(f"[FATAL] {label} 题号不连续: {nums[:10]}...")

    # 1) 五套综合试卷（按类型轮转分卷，每套含所有题型）
    exam_parts = [single, multi, judge, short, fill, comp]
    exam_files, exam_titles = [], []
    for k, suffix in enumerate("ABCDE"):
        qs = []
        for arr in exam_parts:
            qs.extend(arr[i] for i in range(len(arr)) if i % 5 == k)
        name = f"Python程序设计综合试卷_{suffix}.json"
        write_quiz(name, "Python程序设计综合试卷", qs, meta={"exam_variant": suffix})
        exam_files.append(name)
        exam_titles.append(f"{suffix}:{len(qs)}")
    print("五套试卷分卷:", ", ".join(exam_titles))

    # 2) 按题型分册
    def chunk(arr, size):
        return [arr[i:i + size] for i in range(0, len(arr), size)]

    manifest_entries = [
        {
            "id": "py_exam",
            "title": "Python程序设计综合试卷",
            "file": exam_files[0],
            "count": len([q for q in single[:40]] + [q for q in multi[:20]] + [q for q in judge[:20]] + [q for q in short[:2]] + [q for q in fill[:20]] + [q for q in comp[:1]]),
            "category": "python",
            "kind": "exam_pack",
            "variants": exam_files,
        }
    ]
    # 上面的 count 计算只是构造合法值，实际每套相同
    manifest_entries[0]["count"] = len(json.loads((DATA / exam_files[0]).read_text(encoding="utf-8"))["questions"])

    type_banks = []
    specs = [
        ("py_single", "单项选择题", single, 50),
        ("py_multi", "多项选择题", multi, 50),
        ("py_judge", "判断题", judge, 50),
        ("py_fill", "填空题", fill, 50),
        ("py_short", "简答题", short, None),
        ("py_comprehensive", "综合程序设计题", comp, None),
    ]
    cn_num = "一二三四五六七八九十"
    for pid, label, arr, chunk_size in specs:
        groups = chunk(arr, chunk_size) if chunk_size else [arr]
        for idx, group in enumerate(groups):
            if chunk_size and len(groups) > 1:
                title = f"{label}（{cn_num[idx]}）"
                file_title = title
                filename = f"Python程序设计_{label}_{idx + 1}.json"
                qid = f"{pid}_{idx + 1}"
            else:
                title = label
                filename = f"Python程序设计_{label}.json"
                qid = pid
            write_quiz(filename, file_title if chunk_size and len(groups) > 1 else title, group)
            manifest_entries.append(
                {"id": qid, "title": title, "file": filename, "count": len(group), "category": "python"}
            )
            type_banks.append((qid, title, len(group), filename))

    # 独立预测卷若已存在，一并保留在 manifest 中（排在 5 套综合试卷之后）
    predict_path = DATA / "Python期末考预测题.json"
    if predict_path.exists():
        try:
            predict_count = len(json.loads(predict_path.read_text(encoding="utf-8")).get("questions", []))
        except Exception:
            predict_count = 0
        if predict_count:
            manifest_entries.insert(
                1,
                {
                    "id": "py_predict",
                    "title": "Python 期末考预测题",
                    "file": "Python期末考预测题.json",
                    "count": predict_count,
                    "category": "python",
                },
            )

    manifest = {
        "quizzes": manifest_entries,
        "categories": [
            {
                "id": "python",
                "name": "Python程序设计",
                "hint": "五套综合试卷 · 分题型练习",
                "badge": "Python",
                "accent": "emerald",
            }
        ],
    }
    (DATA / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"总题数: 单选{len(single)} 多选{len(multi)} 判断{len(judge)} 填空{len(fill)} 简答{len(short)} 综合{len(comp)} = {sum(actual.values())}")
    print(f"写入 {len(exam_files) + len(type_banks)} 个题库文件 -> {DATA}")
    for qid, title, n, fn in type_banks:
        print(f"  {qid:<18} {title:<14} {n:>3}题  {fn}")
    print("manifest entries:", len(manifest_entries))


if __name__ == "__main__":
    main()
