"""原创答辩稿。只生成输入，不读取验收数据。"""
from io import BytesIO
from uuid import UUID

from lxml import etree as ET
from openpyxl import load_workbook
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


def field(shape, number, offset):
    para = shape.text_frame.paragraphs[0]._p
    node = ET.SubElement(para, qn("a:fld"), type="slidenum",
                         id="{"+str(UUID(int=number+offset)).upper()+"}")
    ET.SubElement(node, qn("a:t")).text = str(number)


def defense(path):
    deck = Presentation()
    deck._element.set("firstSlideNum", "7")

    def box(y, size, *pieces):
        shape = slide.shapes.add_textbox(Inches(.6), Inches(y), Inches(8.8), Inches(.8))
        for piece in pieces:
            run = shape.text_frame.paragraphs[0].add_run()
            run.text = piece
            run.font.name = "Noto Sans CJK SC"
            run.font.size = Pt(size)
        return shape

    for number, (title, note) in enumerate([
        ("检索练习与词汇记忆", "介绍三轮测验的安排。"),
        ("实验结果", "说明每轮满分为一百分。"),
        ("研究局限", "下一步扩大样本。"),
    ], 7):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        box(.5, 30, title)
        if number == 7:
            box(2, 20, "学位论文答辩", "（模拟数据）")
        elif number == 8:
            box(1.5, 18, "第三轮均分为 85 分")
            data = CategoryChartData()
            data.categories = ["第一轮", "第二轮", "第三轮"]
            data.add_series("平均分", [69, 75, 85])
            chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,
                                           *map(Inches, [1, 2.5, 8, 4]), data).chart
            ids = {}
            for node in chart.part._element.iter(qn("c:axId"), qn("c:crossAx")):
                node.set("val", ids.setdefault(node.get("val"), str(len(ids)+1)))
            part = chart.part.chart_workbook.xlsx_part
            wb = load_workbook(BytesIO(part.blob))
            wb.create_sheet("样本")["A1"] = 257
            wb.active["B4"].number_format = "0.00"
            stream = BytesIO()
            wb.save(stream)
            part.blob = stream.getvalue()
        else:
            box(2, 18, "预测试 8", "5 分，复测 85 分")
        notes = slide.notes_slide
        notes.notes_text_frame.text = note
        field(next(s for s in notes.placeholders if s.placeholder_format.idx == 5), number, 100)
        field(slide.shapes.add_textbox(*map(Inches, [9, 6.8, .7, .45])), number, 0)
    deck.save(path)
