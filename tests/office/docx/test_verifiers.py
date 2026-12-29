"""Contradictory examples for the edit checks. No public case IDs or external files."""
from copy import deepcopy
from io import BytesIO
import unittest
from zipfile import ZipFile

from docx import Document
from docx.shared import RGBColor
from lxml import etree as ET

from inline_checks import W14, check_inline
from math_probes import M, check, conversion
from probes import W, check_paragraph
from test_journals import monochrome


def formula(expr):
    doc = ET.Element(W+"body")
    ET.SubElement(doc, W+"p")
    math = ET.SubElement(ET.SubElement(ET.SubElement(doc, W+"p"), M+"oMathPara"), M+"oMath")
    def write(parent, value):
        if isinstance(value, str):
            ET.SubElement(ET.SubElement(parent, M+"r"), M+"t").text = value
        else:
            kind, *args = value
            item = ET.SubElement(parent, M+kind)
            for name, child in args:
                write(ET.SubElement(item, M+name), child)
    for value in expr:
        write(math, value)
    return doc


class Verifiers(unittest.TestCase):
    def test_clear_removes_appearance_and_color_removes_theme_fill(self):
        doc = Document()
        r = doc.add_paragraph().add_run("µ")
        r.bold = True
        props = r._r.rPr
        ET.SubElement(props, W14+"textFill")
        saved = deepcopy(doc._element)
        props.clear()
        clear = ("µ", {"b": False, "i": False, "u": None})
        check_inline(saved, doc._element, "run", clear, [1, "µ", "--clear"])
        for name, value in [("color", "00AA11"), ("sz", "42")]:
            ET.SubElement(props, W+name, {W+"val": value})
            with self.assertRaisesRegex(ValueError, "uncleared"):
                check_inline(saved, doc._element, "run", clear, [1, "µ", "--clear"])
            props.clear()
        r.bold = True
        r.font.color.rgb = RGBColor.from_string("1100AA")
        color = ("µ", {"color": "1100AA"})
        check_inline(saved, doc._element, "run", color, [1, "µ", "--color", "1100AA"])
        props.find(W+"color").set(W+"themeColor", "accent3")
        with self.assertRaisesRegex(ValueError, "theme"):
            check_inline(saved, doc._element, "run", color, [1, "µ", "--color", "1100AA"])

    def test_paragraph_checks_individual_attributes_and_other_content(self):
        doc = Document()
        p = doc.add_paragraph("说明")
        sp = p._p.get_or_add_pPr().get_or_add_spacing()
        sp.set(W+"after", "200")
        old = deepcopy(doc._element)
        sp.set(W+"line", "420")
        sp.set(W+"lineRule", "auto")
        want = (1, 1, {"spacing@line": "420", "spacing@lineRule": "auto"})
        check_paragraph(want, old, doc._element)
        sp.set(W+"after", "2000")
        with self.assertRaises(ValueError):
            check_paragraph(want, old, doc._element)
        sp.set(W+"after", "200")
        doc.sections[0].left_margin = 12700
        with self.assertRaises(ValueError):
            check_paragraph(want, old, doc._element)
        p.style = "Title"
        for names in [("sz",), ("szCs",), ("sz", "szCs")]:
            saved = deepcopy(doc._element)
            run = next(saved.iter(W+"r"))
            for name in names:
                ET.SubElement(run.get_or_add_rPr(), W+name, {W+"val": "24"})
            check_paragraph((1, 1, {"pStyle": "Title"}), saved, doc._element, inherit_size=True)

    def test_refresh_compares_switches_even_with_the_same_text(self):
        from word_refresh import signature
        def get(code):
            doc = Document()
            node = ET.SubElement(doc.add_paragraph()._p, W+"fldSimple", {W+"instr": code})
            ET.SubElement(ET.SubElement(node, W+"r"), W+"t").text = "Zinc, 4"
            data = BytesIO()
            doc.save(data)
            with ZipFile(data) as package:
                return signature(package)
        self.assertEqual(get(" INDEX "), get("INDEX"))
        self.assertNotEqual(get("INDEX"), get(r"INDEX \b obsolete"))

    def test_inline_preserves_untouched_format_and_anchors(self):
        doc = Document()
        doc.add_paragraph("先导实验")
        p = doc.add_paragraph("读数")
        p.add_run("0.").bold = True
        p.add_run("81").italic = True
        p.add_run(" V")
        p._p.append(ET.Element(W+"bookmarkStart", {W+"name": "reading", W+"id": "8"}))
        p._p.append(ET.Element(W+"bookmarkEnd", {W+"id": "8"}))
        before = deepcopy(doc._element)
        for r in p.runs[1:3]:
            r.font.color.rgb = RGBColor.from_string("195B60")
        def verify():
            check_inline(before, doc._element, "run", ("0.81", {"color": "195B60"}), [2])
        verify()
        p.runs[1].bold = None
        with self.assertRaisesRegex(ValueError, "unrequested"):
            verify()
        p.runs[1].bold = True
        p._p.remove(p._p[-1])
        with self.assertRaisesRegex(ValueError, "anchor"):
            verify()

    def test_replacement_cannot_merge_paragraphs_or_lose_formatting(self):
        doc = Document()
        p = doc.add_paragraph("组别")
        p.add_run("b").italic = True
        q = doc.add_paragraph("低温")
        before = deepcopy(doc._element)
        def verify():
            check_inline(before, doc._element, "text", ("b", "B"), [1])
        p.runs[-1].text = "B"
        verify()
        p.runs[-1].italic = None
        with self.assertRaisesRegex(ValueError, "formatting"):
            verify()
        p.add_run(q.text)
        q._p.getparent().remove(q._p)
        with self.assertRaisesRegex(ValueError, "paragraphs"):
            verify()

    def test_math_requires_correct_operands_even_with_identical_text(self):
        good = formula(["P=λ", ("sSup", ("e", "z"), ("sup", "3"))])
        bad = formula(["P=", ("sSup", ("e", "λ"), ("sup", "z3"))])
        expected = (True, ["P=λ", ("sSup", "z", "3")], ())
        check(None, good, expected)
        with self.assertRaisesRegex(ValueError, "operands"):
            check(None, bad, expected)
        for tag, a, b in [("f", "num", "den"), ("rad", "deg", "e"), ("sSub", "e", "sub")]:
            correct = formula([(tag, (a, "uv"), (b, "w"))])
            wrong = formula([(tag, (a, "u"), (b, "vw"))])
            expected = (True, (tag, "uv", "w"), ())
            check(None, correct, expected)
            with self.assertRaisesRegex(ValueError, "operands"):
                check(None, wrong, expected)
        linear = formula(["g^3+z_7=12"])
        native = formula([("sSup", ("e", "g"), ("sup", "3")), "+", ("sSub", ("e", "z"), ("sub", "7")), "=12"])
        conversion(linear, native, ("professional", 1))
        conversion(native, linear, ("linear", None))

    def test_monochrome_includes_cell_and_table_rules(self):
        table = Document().add_table(rows=2, cols=3)._tbl
        for props, tag in [(table.tblPr, "tblBorders"), (table.tr_lst[0].tc_lst[1].tcPr, "tcBorders")]:
            borders = ET.SubElement(props, W+tag)
            rule = ET.SubElement(borders, W+"bottom", {W+"val": "single", W+"color": "auto"})
            monochrome(self, table)
            for key, value in [("color", "A017CF"), ("themeColor", "accent3")]:
                with self.assertRaises(AssertionError):
                    rule.set(W+key, value)
                    monochrome(self, table)
                del rule.attrib[W+key]
        ET.SubElement(table, W+"highlight", {W+"val": "yellow"})
        with self.assertRaises(AssertionError):
            monochrome(self, table)

    def test_equation_anchor_visibility_and_no_reuse_of_existing_properties(self):
        before = formula(["z"])
        doc = deepcopy(before)
        doc.append(formula([("rad", ("deg", "5"), ("e", "x"))])[1])
        want = (True, ("rad", "5", "x"), ())
        check(before, doc, want, [2])
        with self.assertRaisesRegex(ValueError, "anchor|surroundings"):
            check(before, doc, want, [1])
        root = next(doc.iter(M+"rad"))
        pr = ET.Element(M+"radPr")
        root.insert(0, pr)
        ET.SubElement(pr, M+"degHide", {M+"val": "true"})
        with self.assertRaisesRegex(ValueError, "hidden"):
            check(before, doc, want, [2])
        old = formula([("f", ("num", "p"), ("den", "q"))])
        pr = ET.Element(M+"fPr")
        ET.SubElement(pr, M+"type", {M+"val": "bar"})
        next(old.iter(M+"f")).insert(0, pr)
        new = deepcopy(old)
        new[1][0][0].append(deepcopy(next(old.iter(M+"f"))))
        exp = (False, ("f", "p", "q"), ["type=bar"])
        check(old, new, exp)
        list(new.iter(M+"type"))[-1].set(M+"val", "noBar")
        with self.assertRaisesRegex(ValueError, "property"):
            check(old, new, exp)
        new = deepcopy(before)
        pr = ET.Element(M+"rPr")
        ET.SubElement(pr, M+"nor", {M+"val": "off"})
        next(new.iter(M+"r")).insert(0, pr)
        with self.assertRaisesRegex(ValueError, "text format"):
            conversion(before, new, ("normal", 1))
