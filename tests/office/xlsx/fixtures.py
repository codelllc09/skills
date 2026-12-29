"""Fictional inputs. Keep the judge and repair outside the workbooks."""
from datetime import datetime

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


def style(folder):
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
        ws.insert_textbox("A6", "校准说明", {"width": 136, "height": 48})
        chart = wb.add_chart({"type": "line"})
        chart.add_series({"name": "读数 (mV)", "categories": "='读数'!$B$2:$B$4",
                          "values": "='读数'!$C$2:$C$4"})
        ws.insert_chart("C6", chart)
