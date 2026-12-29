"""Inventory a pinned WordEval release. Never open oracle files or gold documents."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

REV = "97fbcdad451e1d263810aa671640f7fa682a83e9"
FILES = {
    "version.json": "707685bcc67802ff9ca895ca437fb879f7d532b71937257c8637345f47eb2a5e",
    "wordeval/atomic/cases.jsonl": "610e7220e55ccc4e91c1038fff458f7e944ac80206dd8a8ce43d1bfbea6727aa",
    "wordeval/atomic/metadata/taxonomy.json": "310b9fb1e4e51ed57981982912bf6054c4eee1031309d4cbc6eb911921f42fbd",
    "wordeval/compositional/cases.jsonl": "5587a5c23a70b5fe630b2effefb77d4250dc73f816d0457a489764758b0566e8",
    "wordeval/compositional/metadata/taxonomy.json": "c6e56c936405916b697b8d923626c4df8cefe2ae8ca5a62dbd4fa3002195ea0c",
}
SKILL = Path(__file__).resolve().parents[3] / "skills/docx"

# Reviewed groups of consecutive instructions, not scores. The digest above fixes line numbers.
TOPICS = [
    (8, "段落"), (17, "字符"), (19, "段落"), (27, "字符"), (29, "段落"), (33, "列表"),
    (38, "文字"), (40, "段落"), (49, "字符"), (53, "段落"), (64, "列表"), (70, "段落"),
    (72, "字符"), (76, "文字特效"), (78, "字符"), (90, "文字特效"), (97, "字符"),
    (100, "文档属性"), (101, "文献"), (102, "分页"), (103, "注释"), (104, "公式"),
    (105, "注释"), (107, "页眉页脚"), (108, "段落"), (109, "索引"), (110, "分页"),
    (111, "目录"), (113, "题注"), (116, "图表"), (123, "注释"), (127, "超链接"),
    (129, "图标"), (131, "SmartArt"), (133, "表格"), (140, "文献"), (148, "封面"),
    (156, "页眉页脚"), (160, "形状"), (167, "页眉页脚"), (169, "公式"), (187, "页码"),
    (191, "表格"), (195, "文字"), (199, "表格"), (205, "目录"), (211, "文本框"),
    (215, "超链接"), (223, "审阅"), (224, "水印"), (226, "图表"), (236, "公式"),
    (237, "表格"), (252, "图片"), (266, "SmartArt"), (298, "表格"), (299, "文本框"),
    (304, "形状"), (306, "文字特效"), (314, "表格"), (342, "图表"), (414, "公式"),
    (418, "形状"), (422, "图标"), (436, "形状"), (464, "图片"), (481, "形状"),
    (491, "SmartArt"), (496, "表格"), (503, "文本框"), (511, "文字特效"), (514, "图片"),
    (517, "形状"), (535, "对象布局"), (546, "图文环绕"),
]


def read(root, name):
    raw = (root / name).read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != FILES[name]:
        raise ValueError(f"unexpected input {name}, use WordEval 1.0.0 at {REV}")
    return raw.decode("utf-8")


def cases(root):
    version = json.loads(read(root, "version.json"))
    if version["id"] != "1.0.0" or version["mutable"]:
        raise ValueError("expected a frozen release")
    commands = {}
    ids = set()
    result = []
    for track in ("atomic", "compositional"):
        prefix = "wordeval/" + track + "/"
        inputs = read(root, prefix + "cases.jsonl").splitlines()
        meta = json.loads(read(root, prefix + "metadata/taxonomy.json"))
        index = {item["case_id"]: item for item in meta}
        if not len(meta) == len(inputs) == len(index) == version["case_counts"][track]:
            raise ValueError("metadata count differs")
        for line, text in enumerate(inputs, 1):
            item = json.loads(text)
            cid = item["case_id"]
            if cid in ids or cid not in index or not item["instruction"].strip():
                raise ValueError(f"duplicate or incomplete case {cid}")
            ids.add(cid)
            info = index[cid]
            if track == "atomic":
                key = info["source_key"]
                if key in commands:
                    raise ValueError(f"duplicate operation {key}")
                commands[key] = line
                keys = [key]
            else:
                keys = info["atomic_commands"]
                if len(keys) != info["operation_count"] or not keys:
                    raise ValueError(f"inconsistent composition {cid}")
            result.append(dict(item, track=track, line=line, keys=keys,
                               steps=[commands[key] for key in keys]))
    return result


def topic(n):
    return next(title for end, title in TOPICS if n <= end)


def scope(n):
    """Editorial estimate for interactive review, independent of the official track."""
    if (30 <= n <= 33 or 49 <= n <= 53 or 58 <= n <= 68 or 98 <= n <= 101
            or n in {106, 107, 109, 111, 118, 121, 122, 214, 215, 216, 217, 220, 221, 223, 224, 227, 228, 233, 234}
            or 134 <= n <= 156 or 161 <= n <= 167 or 170 <= n <= 187 or 203 <= n <= 205):
        return 2
    if (1 <= n <= 29 or 34 <= n <= 38 or 41 <= n <= 48 or 54 <= n <= 57 or 69 <= n <= 97
            or n in {104, 124, 125, 126, 127, 192, 193, 194, 195, 212, 213, 218, 219, 222}):
        return 0
    return 1


def join(items):
    return "、".join(dict.fromkeys(items))


def inventory(rows, recipes, results):
    from field_probes import refresh_flag
    for row in rows:
        code = (row["track"], row["line"])
        status = results.get(code, "未运行")
        covered = [("atomic", n) in recipes for n in row["steps"]]
        if code in recipes:
            state = "直接支持" if status == "本地通过" else "待实测"
            if status == "缺少命令":
                state = "缺少入口"
            if status == "本地失败":
                state = "存在缺陷"
        elif any(covered):
            state = "部分支持"
        else:
            state = "缺少入口"
        missing = [key for n, key in zip(row["steps"], row["keys"]) if ("atomic", n) not in recipes]
        gap = "" if code in recipes else join(missing)
        if not gap and code not in recipes:
            gap = "缺组合验证"
        if status == "本地失败":
            gap = "见本地失败记录"
        if status == "缺少命令":
            gap = "所测版本缺少此命令或参数"
        if "待刷新" in status or status == "待桌面刷新":
            state, gap = "待桌面刷新", "需桌面 Word 刷新并回读域"
        entry = [recipes[code][0]] if code in recipes else [
            recipes[("atomic", n)][0] for n, ok in zip(row["steps"], covered) if ok]
        if flag := refresh_flag(code):
            entry.append("word_refresh "+flag)
        level = max(scope(n) for n in row["steps"])
        yield {"题号": row["case_id"], "类型": row["track"], "行": row["line"],
               "主题": join(topic(n) for n in row["steps"]), "操作数": len(row["steps"]),
               "建议首检": ("目标与邻文", "对象与相关页", "全部受影响范围")[level],
               "能力": state, "实测": status, "入口": join(x for x in entry if x),
               "涉及操作": join(row["keys"]), "待补": gap,
               "题面": f"https://github.com/microsoft/WordEval/blob/{REV}/wordeval/{row['track']}/cases.jsonl#L{row['line']}"}


def verify_inputs(root, inputs):
    digest = Path(__file__).with_name("inputs.sha256").read_text(encoding="ascii").splitlines()
    pinned = {name: key for key, name in (row.split("  ", 1) for row in digest)}
    if len(digest) != len(pinned) or set(pinned) != inputs:
        raise ValueError("input manifest differs from the selected cases")
    for name, expected in pinned.items():
        path = root / name
        if path.is_file():
            with path.open("rb") as f:
                actual = sha256()
                for block in iter(lambda: f.read(262144), b""):
                    actual.update(block)
            if actual.hexdigest() != expected:
                raise ValueError(f"{name}: unexpected public input")


def main():
    from probes import plans, run
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="WordEval repository root")
    parser.add_argument("out", type=Path, help="new report directory")
    parser.add_argument("--probe", action="store_true", help="run curated tool checks on public inputs")
    parser.add_argument("--word", action="store_true", help="also refresh field results in an idle Windows desktop Word")
    parser.add_argument("--skill", type=Path, default=SKILL)
    parser.add_argument("--schemas", type=Path, help="local ECMA-376 Part 4 archive for --probe")
    args = parser.parse_args()
    if args.schemas and not args.probe:
        parser.error("--schemas needs --probe")
    if args.word and (not args.probe or sys.platform != "win32"):
        parser.error("--word requires --probe and an interactive Windows desktop")
    rows = cases(args.root)
    recipes = plans()
    if not set(recipes) <= {(r["track"], r["line"]) for r in rows}:
        raise ValueError("unmatched probe")
    inputs = {f"wordeval/{r['track']}/{r['input_document']}" for r in rows if (r["track"], r["line"]) in recipes}
    if args.probe:
        verify_inputs(args.root, inputs)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "inputs.txt").write_text("".join(p+"\n" for p in sorted(inputs)), encoding="utf-8")
    results = run(args, rows, recipes) if args.probe else {}
    table = list(inventory(rows, recipes, results))
    with (args.out / "coverage.csv").open("x", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=table[0])
        writer.writeheader()
        writer.writerows(table)
    for track in ("atomic", "compositional"):
        group = [r for r in table if r["类型"] == track]
        print(track, len(group), dict(Counter(r["能力"] for r in group)))
    print("local checks", dict(Counter(r["实测"] for r in table)))
    expected = {"本地通过"} if args.word else {"本地通过", "结构通过，待刷新", "待桌面刷新"}
    return int(args.probe and any(v not in expected for v in results.values()))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
