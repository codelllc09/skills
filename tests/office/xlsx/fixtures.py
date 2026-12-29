"""Fictional inputs. Keep the judge and repair outside the workbooks."""
from datetime import datetime
from io import BytesIO
from zipfile import ZipFile

from lxml import etree as ET
import xlsxwriter


def samples(folder):
    with xlsxwriter.Workbook(folder/"samples.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("样本")
        ws.set_column("A:A", 24)
        ws.set_column("B:D", 12, wb.add_format({"num_format": "@"}), {"level": 1})
        ws.set_column("F:G", 10, None, {"hidden": True})
        ws.merge_range("A1:D1", "本周样本", wb.add_format({"bold": True, "align": "center"}))
        ws.write_row("A2", ["编号", "状态", "备注", "批次"])
        ws.write_row("A3", ["0012345678901234567", "收阳", "复核", "001"])
        ws.write_row("A4", ["0012345678901234568", "待检", "复核", "002"])
        ws.write("F3", "保留")


def calibration(folder, *, native=False):
    """A grouped calculation, ordinary summary, styled blank and calculation chain."""
    buf = BytesIO()
    with xlsxwriter.Workbook(buf) as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("校准")
        ws.set_column("A:A", 24)
        ws.set_column("B:G", 15)
        fmt = wb.add_format({"num_format": "0.00", "bg_color": "#E8F5F0"})
        ws.write_row("A1", ["编号", "读数", "倍率", "校准值", "统计", "结果", "判定"])
        for i, value in enumerate((3, 6, 9), 2):
            ws.write_string(f"A{i}", f"003456789012345678{i}")
            ws.write_number(f"B{i}", value)
            ws.write_formula(f"D{i}", f"=B{i}*$C$2", fmt, value*2)
        ws.write_number("C2", 2)
        ws.write_column("E2", ["合计", "均值"])
        ws.write_formula("F2", "=SUM(B2:B4)", fmt, 18)
        ws.write_formula("F3", "=F2/COUNT(D2:D4)", fmt, 6)
        ws.write_blank("G2", None, fmt)
        if native:
            emphasis = wb.add_format({"bold": True, "font_color": "#803400"})
            ws.set_column("H:H", 16)
            for key in ("H2", "H3"):
                ws.write_rich_string(key, "批次", emphasis, "已核")
            hidden = wb.add_worksheet("核对")
            hidden.hide()
            for i in (2, 3, 4):
                hidden.write_formula(f"B{i}", f"='校准'!D{i}", None, 6*(i-1))
        ws.insert_textbox("A6", "按校准值统计", {"width": 140, "height": 40})
        chart = wb.add_chart({"type": "column"})
        chart.add_series({"values": "='校准'!$D$2:$D$4"})
        ws.insert_chart("D6", chart)
    with ZipFile(buf) as src, ZipFile(folder/"calibration.xlsx", "x") as dst:
        for name in src.namelist():
            node = ET.fromstring(src.read(name))
            if name == "xl/worksheets/sheet1.xml" or (native and name == "xl/worksheets/sheet2.xml"):
                col = "D" if name.endswith("sheet1.xml") else "B"
                for i in (2, 3, 4):
                    formula = node.find(f'.//{{*}}c[@r="{col}{i}"]/{{*}}f')
                    formula.attrib.update({"t": "shared", "si": "5"})
                    if i == 2:
                        formula.set("ref", f"{col}2:{col}4")
                    else:
                        formula.text = None
            elif name == "xl/_rels/workbook.xml.rels":
                ET.SubElement(node, node[0].tag, Id="rId20", Target="calcChain.xml",
                              Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain")
            elif name == "[Content_Types].xml":
                ET.SubElement(node, node.find("{*}Override").tag, PartName="/xl/calcChain.xml",
                              ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml")
            dst.writestr(name, ET.tostring(node))
        chain = ET.Element("calcChain", xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main")
        for addr in ("D2", "D3", "D4", "F2", "F3"):
            ET.SubElement(chain, "c", r=addr, i="1")
        dst.writestr("xl/calcChain.xml", ET.tostring(chain))


def reading(folder):
    with xlsxwriter.Workbook(folder/"reading.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        raw = wb.add_worksheet("记录")
        raw.set_column("A:C", 20)
        raw.write_row("A1", ["通道", "次数", "单次能耗 (mWh)"])
        raw.write_row("A2", ["甲", 4, 6])
        raw.write_row("A3", ["乙", 6, 4])
        ws = wb.add_worksheet("汇总")
        ws.set_column("A:B", 20)
        ws.write_row("A1", ["通道", "能耗 (mWh)"])
        ws.write_column("A2", ["甲", "乙", "总能耗"])
        for key in ("B2", "B3"):
            ws.write_formula(key, """=IF(COUNT('记录'!B2)=0,"",'记录'!B2*'记录'!C2)""", None, 24)
        ws.write_formula("B4", '=IF(COUNT(B2:B3)=2,SUM(B2:B3),"缺测")', None, 48)


def charts(folder):
    for name in ("batches", "scatter"):
        with xlsxwriter.Workbook(folder/(name+".xlsx")) as wb:
            wb.set_properties({"created": datetime(2026, 1, 1)})
            sheet = wb.add_worksheet("测量")
            batches = name == "batches"
            sheet.write_row("A1", ["批次" if batches else "时点 (s)", "浓度 (mg/L)"])
            sheet.write_column("A2", ["002", "010", "099"] if batches else [1, 2, 3])
            sheet.write_column("B2", [3, 6, 9] if batches else [5, 0, 8])
            chart = wb.add_chart({"type": "column" if batches else "scatter"})
            chart.add_series({"name": "浓度", "categories": "='测量'!$A$2:$A$4", "values": "='测量'!$B$2:$B$4"})
            sheet.insert_chart("D2", chart)


def style(folder, *, twin=False):
    with xlsxwriter.Workbook(folder/"style.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("读数")
        ws.set_column("A:A", 26)
        ws.set_column("B:E", 17)
        ws.write_row("A1", ["样品编号", "批次", "读数 (mV)", "两倍读数 (mV)", "状态"])
        ident = wb.add_format({"num_format": "@", "bg_color": "#F0F5FF"})
        fmt = wb.add_format({"num_format": "0.00", "font_color": "#164152", "font_size": 12,
                             "italic": True, "bg_color": "#E8F5F0", "bottom": 1})
        emphasis = wb.add_format({"bold": True, "font_color": "#803400"})
        for i, value in enumerate([12.25, 0, 8.5], 2):
            ws.write_string(f"A{i}", f"003456789012345678{i}", ident)
            ws.write_string(f"B{i}", f"00{i}")
            ws.write_number(f"C{i}", value, fmt)
            ws.write_formula(f"D{i}", f"=C{i}*2", fmt, value*2)
        ws.write_rich_string("E2", "批次", emphasis, "已核")
        if twin:
            ws.write_rich_string("E3", "批次", emphasis, "已核")
        ws.insert_textbox("A6", "校准说明", {"width": 136, "height": 48})
        chart = wb.add_chart({"type": "line"})
        chart.add_series({"name": "读数 (mV)", "categories": "='读数'!$B$2:$B$4",
                          "values": "='读数'!$C$2:$C$4"})
        ws.insert_chart("C6", chart)
