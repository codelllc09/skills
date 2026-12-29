"""Generated dynamic arrays. Scores are checked separately from the cached outputs."""
from datetime import datetime
from itertools import chain, product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter

from local import PART, only_sheet, rejected
from round1 import change_cell, cli, compare
from package_io import save
from scenarios import edit
from table_cases import alter
from workbook import worksheets


def fixture(path):
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("收样")
        sheet.write("A1", "本周收阳")
        sheet.write_row("A2", ["批次", "入选", "备注", "入选批次", "", "汇总"])
        sheet.write_column("A3", [11, 17, 23, 29, 31, 37])
        sheet.write_column("B3", [1, 0, 1, 1, 0, 1])
        sheet.write_dynamic_array_formula("D3:D6", '=FILTER(A3:A8,B3:B8=1,"")', None, 11)
        sheet.write_column("D4", [23, 29, 37])
        sheet.write_formula("F3", "=SUM(_xlfn.ANCHORARRAY(D3))", None, 100)
        sheet.write_formula("F4", "=ROWS(_xlfn.ANCHORARRAY(D3))", None, 4)
        sheet.write_string("C3", "0034567890123456789")
        sheet.insert_textbox("A10", "独立校验")


def structure(folder):
    src = folder/"original.xlsx"
    fixture(src)
    (report,), = cli("workbook.py", "check", src, local=True)
    assert report["spills"] == 3
    cli("validate.py", src, "--final", local=True)

    def occupy(cell):
        formula = ET.Element(cell.tag[:-1]+"f")
        formula.text = "20+3"
        cell.insert(0, formula)

    for i, (cell, issue, modify) in enumerate((
            ("D4", "D4", lambda c: c.getparent().remove(c)),
            ("D5", "D5", lambda c: c.remove(c.find("{*}v"))),
            ("D4", "D4", occupy),
            ("D3", "metadata", lambda c: c.set("cm", "9")),
            ("D3", "metadata", lambda c: c.attrib.pop("cm")),
            ("D3", "anchor", lambda c: c.find("{*}f").set("ref", "D2:D6")),
            ("F3", "overlapping", lambda c: c.find("{*}f").set("ref", "F3:F4")),
            ("D3", "large", lambda c: c.find("{*}f").set("ref", "D3:XFD1048576")),
    )):
        bad = folder/f"bad-{i}.xlsx"
        change_cell(src, bad, 1, cell, modify)
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert issue in row["invalid_spills"], row
        report, = cli("validate.py", bad, "--final", fails=True, local=True)
        assert issue in str(report["issues"]), report
    for name, part, action in (
        ("collapsed", "xl/metadata.xml", lambda root: root.find(".//{*}dynamicArrayProperties").set("fDynamic", "0")),
        ("missing", "xl/_rels/workbook.xml.rels", lambda root: root.remove(root.find("{*}Relationship[@Target='metadata.xml']"))),
        ("record", "xl/metadata.xml", lambda root: root.find(".//{*}rc").set("v", "1")),
    ):
        bad = folder/f"{name}.xlsx"
        alter(src, bad, part, action)
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert "metadata" in row["invalid_spills"]
        cli("validate.py", bad, "--final", fails=True, local=True)
    data = folder/"input.json"
    data.write_text(json.dumps({"收样!B4": 1}))
    for addr in ("D3", "F3"):
        bad = folder/f"constant-{addr}.xlsx"
        change_cell(src, bad, 1, addr, lambda c: c.remove(c.find("{*}f")))
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert addr in row["invalid_spills"] and "without an array formula" in row["invalid_spills"]
        cli("validate.py", bad, "--final", fails=True, local=True)
        rejected("without an array formula", "workbook.py", "edit", bad, data, folder/"stale.xlsx")
    one = folder/"one.xlsx"
    with xlsxwriter.Workbook(one) as book:
        sheet = book.add_worksheet()
        sheet.write_dynamic_array_formula("B1:B2", "=SEQUENCE(2)", None, 1)
        sheet.write("B2", 2)
    constant = folder/"no-formula.xlsx"
    change_cell(one, constant, 1, "B1", lambda c: c.remove(c.find("{*}f")))
    (row,), = cli("workbook.py", "check", constant, fails=True, local=True)
    assert row["formulas"] == 0 and "B1" in row["invalid_spills"]
    scalar, clean = folder/"scalar.xlsx", folder/"ordinary.xlsx"

    def replace(cell):
        formula = cell.find("{*}f")
        formula.attrib.clear()
        formula.text = "1*1"
    change_cell(one, scalar, 1, "B1", replace)
    for bad in (constant, scalar):
        (row,), = cli("workbook.py", "check", bad, fails=True, local=True)
        assert "B1" in row["invalid_spills"]
        cli("validate.py", bad, "--final", fails=True, local=True)
        cli("workbook.py", "verify", bad, fails=True, local=True)
        rejected("without an array formula", "workbook.py", "recalc", bad, folder/"rebuilt.xlsx")
    change_cell(scalar, clean, 1, "B1", lambda c: c.attrib.pop("cm"))
    cli("workbook.py", "check", clean, local=True)
    cli("validate.py", clean, "--final", local=True)
    rejected("dynamic", "workbook.py", "recalc", src, folder/"unsafe.xlsx")


def labels(folder):
    src, data, out = folder/"original.xlsx", folder/"data.json", folder/"out.xlsx"
    fixture(src)
    original = src.read_bytes()
    data.write_text(json.dumps({"收样!A1": "本周收样"}))
    (row,), = cli("workbook.py", "edit", src, data, out, local=True)
    assert row["validation"] == "local" and row["changed"] == ["A1"] and row["formulas"] == 3
    assert src.read_bytes() == original
    before, after = only_sheet(src, out)
    target = ".//{*}c[@r='A1']"
    cell = after.find(target)
    assert cell.findtext("{*}is/{*}t") == "本周收样"
    cell.getparent().replace(cell, before.find(target))
    # Compare everything else, including array refs, metadata indices and spill caches.
    with ZipFile(src) as book:
        assert ET.tostring(after) == ET.tostring(ET.fromstring(book.read(PART)))
    cli("workbook.py", "check", out, local=True)
    bad = folder/"unsafe.xlsx"
    for addr in ("D3", "D4", "D6", "F3"):
        data.write_text(json.dumps({"收样!"+addr: "占位"}))
        rejected("spill result", "workbook.py", "edit", src, data, bad)
        rejected("spill result", "workbook.py", "formula", src, data, "--replace-values", bad)
    data.write_text(json.dumps({"收样!A1": "新标题"}))
    for i, formula in enumerate(('_xlfn._xlws.FILTER(A3:A8,B3:B8=1,A1)', 'LEN(INDIRECT("A1"))',
                                 '_xlfn._xlws.FILTER(A3:A8,OFFSET(B3,0,0,6)=1,"")', 'CUSTOM(A3:A8)')):
        other = folder/f"formula-{i}.xlsx"
        change_cell(src, other, 1, "D3", lambda c: setattr(c.find("{*}f"), "text", formula))
        rejected("dynamic", "workbook.py", "edit", other, data, bad)
    for i, target in enumerate(("A2:A3", "A1:A2")):
        other, dest = folder/f"hidden-{i}.xlsx", folder/f"updated-{i}.xlsx"
        with xlsxwriter.Workbook(other) as book:
            sheet = book.add_worksheet("收样")
            sheet.write_column("A1", ["旧标题", "甲", "乙"])
            hidden = book.add_worksheet("核算")
            hidden.hide()
            hidden.write_dynamic_array_formula("B1:B2", f"=UNIQUE('收样'!{target})", None, "甲")
            hidden.write("B2", "乙")
        if i:
            rejected("dynamic", "workbook.py", "edit", other, data, dest)
        else:
            cli("workbook.py", "edit", other, data, dest, local=True)
            only_sheet(other, dest)


def matrix(path):
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("复验")
        sheet.write("A1", "检测清单")
        sheet.write_column("A3", [f"00123456789012345{i:02d}" for i in range(6)])
        sheet.write_column("B3", [13, 0, 18, -4, 33, 13])
        sheet.write_column("C3", [1, 0, 1, 1, 0, 1])
        sheet.write_dynamic_array_formula("E3:F6", '=FILTER($A$3:$B$8,$C$3:$C$8>0,"")', None, "0012345678901234500")
        sheet.write_column("E4", ["0012345678901234502", "0012345678901234503", "0012345678901234505"])
        sheet.write_column("F3", [13, 18, -4, 13])
        for col, fn, value in (("H", "SUM", 40), ("I", "ROWS", 4), ("J", "COLUMNS", 2), ("K", "COUNT", 4)):
            sheet.write_formula(col+"3", "="+fn+"(_xlfn.ANCHORARRAY(E3))", None, value)
        sheet.write_dynamic_array_formula("L3:L7", "=UNIQUE(B3:B8)", None, 13)
        sheet.write_column("L4", [0, 18, -4, 33])
        sheet.write_dynamic_array_formula("M3:M8", "=SORT(B3:B8,1,-1)", None, 33)
        sheet.write_column("M4", [18, 13, 13, 0, -4])
        sheet.write_dynamic_array_formula("N3:O5", "=SEQUENCE(3,2,1,3)", None, 1)
        sheet.write("O3", 4)
        sheet.write_row("N4", [7, 10])
        sheet.write_row("N5", [13, 16])


def status_sheet(path):
    with xlsxwriter.Workbook(path) as book:
        book.set_properties({"created": datetime(2026, 1, 1)})
        sheet = book.add_worksheet("复验")
        sheet.write_row("A1", ["按状态筛选", "当前条件", "合格"])
        sheet.write_row("A2", ["批次", "读数", "状态", "", "入选批次", "读数"])
        sheet.write_column("A3", [f"00123456789012345{i:02d}" for i in range(6)])
        sheet.write_column("B3", [13, 0, 18, -4, 33, 13])
        sheet.write_column("C3", ["合格", "复验", "复验", "合格", "复验", "留样"])
        sheet.write_dynamic_array_formula("E3:F4", '=FILTER($A$3:$B$8,$C$3:$C$8=$C$1,"")', None, "0012345678901234500")
        sheet.write("E4", "0012345678901234503")
        sheet.write_column("F3", [13, -4])
        sheet.write_formula("H3", "=SUM(_xlfn.ANCHORARRAY(E3))", None, 9)
        sheet.write_formula("I3", "=COUNT(_xlfn.ANCHORARRAY(E3))", None, 2)
        sheet.write_dynamic_array_formula("K3:K5", '=FILTER(B3:B8,C3:C8="复验","")', None, 0)
        sheet.write_column("K4", [18, 33])
        sheet.write_formula("L3", "=SUM(_xlfn.ANCHORARRAY(K3))", None, 51)


def criteria(folder):
    src, data, out = folder/"status.xlsx", folder/"input.json", folder/"updated.xlsx"
    status_sheet(src)
    before = src.read_bytes()
    data.write_text(json.dumps({"复验!C1": "复验"}))
    (row,), = cli("workbook.py", "edit", src, data, out, local=True)
    assert row["validation"] == "spills" and row["checked_spills"] == 5
    assert row["resized"] == {"E3": "E3:F5"}
    old, new = only_sheet(src, out)
    assert [n.text for n in old.iter("{*}f")] == [n.text for n in new.iter("{*}f")]
    assert compare(out, {"复验!E3": "0012345678901234501", "复验!E5": "0012345678901234504",
                         "复验!F3": 0, "复验!F4": 18, "复验!F5": 33, "复验!H3": 51,
                         "复验!I3": 3, "复验!L3": 51}, 0)["passed"]
    trials = [
        {"set": {"复验!C1": "无"}, "expect": {"复验!E3": "", "复验!E4": None, "复验!H3": 0,
                                            "复验!I3": 0, "复验!L3": 51}},
        {"set": {"复验!C1": "pass", "复验!C3": "Pass ", "复验!C4": "Pass", "复验!C5": "PASS"},
         "expect": {"复验!H3": 18, "复验!I3": 2, "复验!L3": 33, "复验!K4": None}},
    ]
    data.write_text(json.dumps(trials))
    results, = cli("workbook.py", "trial", out, data, local=True)
    assert len(results) == 2 and all(item["passed"] for item in results)
    for value in (1, None, "ＰＡＳＳ"):
        data.write_text(json.dumps({"复验!C3": value}))
        rejected("dynamic array", "workbook.py", "edit", src, data, folder/"unsafe.xlsx")
    stale = folder/"stale.xlsx"
    change_cell(src, stale, 1, "F4", lambda c: setattr(c.find("{*}v"), "text", "42"))
    (row,), = cli("workbook.py", "check", stale, fails=True, local=True)
    assert row["stale_spills"] == ["F4"]
    assert src.read_bytes() == before
    limits, result = folder/"limits.xlsx", folder/"limits-out.xlsx"
    with xlsxwriter.Workbook(limits) as book:
        sheet = book.add_worksheet("读数")
        sheet.write_row("A1", [2, "留样"])
        sheet.write_column("A2", [1, 2, 3])
        sheet.write_column("B2", ["留样", "复验", "合格"])
        sheet.write_dynamic_array_formula("C2:C3", '=FILTER(A2:A4,A2:A4>=A1,"")', None, 2)
        sheet.write("C3", 3)
        sheet.write_dynamic_array_formula("D2:D3", '=FILTER(A2:A4,B2:B4<>B1,"")', None, 2)
        sheet.write("D3", 3)
    data.write_text(json.dumps({"读数!A1": 3, "读数!B1": "复验"}))
    cli("workbook.py", "edit", limits, data, result, local=True)
    assert compare(result, {"读数!C2": 3, "读数!C3": None, "读数!D2": 1, "读数!D3": 3}, 0)["passed"]


def caches(folder):
    src, simple = folder/"matrix.xlsx", folder/"filter.xlsx"
    matrix(src)
    fixture(simple)
    for path, count in [(src, 8), (simple, 3)]:
        (report,), = cli("workbook.py", "check", path, local=True)
        assert report["spills"] == report["checked_spills"] == count
    for i, (base, key) in enumerate([(simple, "D5"), (simple, "F3"), (simple, "F4"), (src, "E4"),
                                     (src, "F4"), (src, "J3"), (src, "K3"), (src, "L7"), (src, "M5"), (src, "O4")]):
        bad = folder/f"stale-{i}.xlsx"
        change_cell(base, bad, 1, key, lambda c: setattr(c.find("{*}v"), "text", "1" if key == "E4" else "777"))
        (report,), = cli("workbook.py", "check", bad, local=True, fails=True)
        assert report["stale_spills"] == [key], report
    short = folder/"short.xlsx"
    change_cell(simple, short, 1, "D3", lambda c: c.find("{*}f").set("ref", "D3:D5"))
    (report,), = cli("workbook.py", "check", short, local=True, fails=True)
    assert report["stale_spills"] == ["D3"]
    for i, formula in enumerate(("SUM(A3:A8*B3:B8)", "_xlfn.SEQUENCE(1000000,2)",
                                 '_xlfn._xlws.FILTER(A3:A8,B3:B8="1","")',
                                 '_xlfn._xlws.FILTER(A3:A8,B3:B8=1.5,"")')):
        unknown = folder/f"unknown-{i}.xlsx"
        change_cell(simple, unknown, 1, "D3", lambda c: setattr(c.find("{*}f"), "text", formula))
        (report,), = cli("workbook.py", "inspect", unknown, local=True)
        assert report["unchecked_spills"] == ["D3", "F3", "F4"] and report["checked_spills"] == 0


def resize(folder):
    src, data = folder/"filter.xlsx", folder/"edits.json"
    fixture(src)
    original = src.read_bytes()
    current = src
    cases = [
        ({"收样!B4": 1}, [11, 17, 23, 29, 37]),
        ({"收样!B3": 0, "收样!B6": 0}, [17, 23, 37]),
        ({f"收样!B{i}": 0 for i in range(3, 9)}, []),
        ({"收样!B5": 1, "收样!B7": 1}, [23, 31]),
    ]
    for i, (change, expected) in enumerate(cases):
        data.write_text(json.dumps(change))
        dst = folder/f"stage-{i}.xlsx"
        (row,), = cli("workbook.py", "edit", current, data, dst, local=True)
        assert row["validation"] == "spills" and row["checked_spills"] == 3
        ref = "D3" if not expected else "D3:D"+str(2+len(expected))
        assert row["resized"] == {"D3": ref}
        before, after = only_sheet(current, dst)
        assert [f.text for f in before.iter("{*}f")] == [f.text for f in after.iter("{*}f")]
        assert after.find(".//{*}c[@r='D3']/{*}f").get("ref") == ref
        assert after.find(".//{*}c[@r='D3']").get("cm") == "1"
        assert after.findtext(".//{*}c[@r='F3']/{*}v") == str(sum(expected))
        assert after.findtext(".//{*}c[@r='F4']/{*}v") == str(len(expected) or 1)
        for n, result in enumerate(expected or [""], 3):
            assert after.findtext(f".//{{*}}c[@r='D{n}']/{{*}}v") == str(result)
        for n in range(3+(len(expected) or 1), 9):
            assert after.find(f".//{{*}}c[@r='D{n}']") is None
        cli("validate.py", dst, "--final", local=True)
        current = dst
    assert original == src.read_bytes()
    matrix_file, out = folder/"lots.xlsx", folder/"filtered.xlsx"
    matrix(matrix_file)
    data.write_text(json.dumps({"复验!C4": 1, "复验!C7": 1, "复验!B4": 13}))
    (report,), = cli("workbook.py", "edit", matrix_file, data, out, local=True)
    assert report["resized"] == {"E3": "E3:F8", "L3": "L3:L6"}
    _, after = only_sheet(matrix_file, out)
    assert after.find(".//{*}c[@r='L7']") is None
    for key, value in {"E4": "0012345678901234501", "E8": "0012345678901234505", "H3": 86,
                       "I3": 6, "J3": 2, "K3": 6, "M7": 13, "M8": -4, "O5": 16}.items():
        node = after.find(f".//{{*}}c[@r='{key}']")
        assert node.findtext("{*}v") == str(value)
        if isinstance(value, str):
            assert node.get("t") == "str"
    cli("workbook.py", "check", out, local=True)
    trials = [{"set": {"收样!B4": 1}, "expect": {"收样!D7": 37, "收样!F3": 117, "收样!F4": 5}},
              {"set": {"收样!B3": 0}, "expect": {"收样!D6": None, "收样!F3": 89, "收样!F4": 3}},
              {"set": cases[2][0], "expect": {"收样!D3": "", "收样!F3": 0, "收样!F4": 1}}]
    data.write_text(json.dumps(trials))
    results, = cli("workbook.py", "trial", src, data, local=True)
    assert len(results) == 3 and all(r["passed"] for r in results)
    assert original == src.read_bytes()


def selections(folder):
    # Alternate small and large results. Each input is the previous output.
    masks = sorted(product((0, 1), repeat=6), key=sum)
    ordered = list(chain.from_iterable(zip(masks[:len(masks)//2], reversed(masks))))
    assert len(set(ordered)) == 64
    for build, name, flag, amounts in (
        (fixture, "收样", "B", [11, 17, 23, 29, 31, 37]),
        (matrix, "复验", "C", [13, 0, 18, -4, 33, 13]),
    ):
        path = folder/f"{name}.xlsx"
        build(path)
        for flags in ordered:
            out = folder/(name+"".join(map(str, flags))+".xlsx")
            change = {f"{name}!{flag}{i}": v for i, v in enumerate(flags, 3)}
            with ZipFile(path) as book:
                sheets = {s: (p, state) for p, s, state in worksheets(book)}
                parts, (report,) = edit(book, sheets, change, allow_local=True)
                assert report["validation"] == "spills"
                save(book, out, parts)
            before, after = only_sheet(path, out)
            assert [f.text for f in before.iter("{*}f")] == [f.text for f in after.iter("{*}f")]
            indices = [i for i, flag_ in enumerate(flags) if flag_]
            values = [amounts[i] for i in indices]
            count = len(values)
            if build is fixture:
                expected = {"F3": sum(values), "F4": count or 1}
                columns = {"D": values or [""]}
            else:
                expected = {"H3": sum(values), "I3": count or 1, "J3": 2 if count else 1, "K3": count}
                columns = {"E": [f"00123456789012345{i:02d}" for i in indices] or [""], "F": values}
            for column, data in columns.items():
                for i in range(6):
                    expected[f"{column}{i+3}"] = data[i] if i < len(data) else None
            result = compare(out, {name+"!"+k: v for k, v in expected.items()}, 0)
            assert result["passed"], (name, flags, result)
            path = out


def guard_edits(folder):
    src, data, bad = folder/"filter.xlsx", folder/"data.json", folder/"bad.xlsx"
    fixture(src)
    data.write_text(json.dumps({"收样!B4": 1}))

    def extend(root, *, value=None):
        row = root.find(".//{*}row[@r='7']")
        cell = ET.SubElement(row, row[0].tag, r="D7", s="0")
        if value is not None:
            ET.SubElement(cell, cell.tag[:-1]+"v").text = str(value)

    for i, (error, action) in enumerate((
        ("D7: dynamic spill blocked", lambda t: extend(t, value=0)),
        ("D5: stale", lambda t: setattr(t.find(".//{*}c[@r='D5']/{*}v"), "text", "777")),
        ("F3: stale", lambda t: setattr(t.find(".//{*}c[@r='F3']/{*}v"), "text", "99")),
        ("dynamic array", lambda t: setattr(t.find(".//{*}c[@r='D3']/{*}f"), "text", "OTHER(A3:A8)")),
        ("dynamic cell metadata", lambda t: t.find(".//{*}c[@r='D5']").set("vm", "1")),
    )):
        other = folder/f"other-{i}.xlsx"
        alter(src, other, PART, action)
        before = other.read_bytes()
        rejected(error, "workbook.py", "edit", other, data, bad)
        assert before == other.read_bytes()
    blank, result, shrunk = folder/"blank.xlsx", folder/"full.xlsx", folder/"shrunk.xlsx"
    alter(src, blank, PART, extend)
    cli("workbook.py", "edit", blank, data, result, local=True)
    data.write_text(json.dumps({"收样!B4": 0}))
    cli("workbook.py", "edit", result, data, shrunk, local=True)
    with ZipFile(shrunk) as book:
        node = ET.fromstring(book.read(PART)).find(".//{*}c[@r='D7']")
        assert node.get("s") == "0" and len(node) == 0
    for i, extra in enumerate(("merged", "mixed", "outside")):
        other = folder/(extra+".xlsx")
        with xlsxwriter.Workbook(other) as book:
            sheet = book.add_worksheet("收样")
            sheet.write("A1", 2)
            sheet.write_dynamic_array_formula("B1:B2", "=SEQUENCE(A1)", None, 1)
            sheet.write("B2", 2)
            if i == 0:
                sheet.merge_range("B3:C3", "")
            if i == 1:
                sheet.write_formula("C3", "=SUM(B1:B2)", None, 3)
        data.write_text(json.dumps({"收样!A1": 3}))
        rejected(("blocked", "mixed", "outside")[i], "workbook.py", "edit", other, data, bad)
    data.write_text(json.dumps({"收样!B4": 0.5}))
    rejected("dynamic array", "workbook.py", "edit", src, data, bad)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        {"structure": structure, "labels": labels, "caches": caches, "criteria": criteria,
         "resize": resize, "selections": selections, "guard_edits": guard_edits}[sys.argv[1]](Path(temp))
