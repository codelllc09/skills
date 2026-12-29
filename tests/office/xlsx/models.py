"""Synthetic models for date conversion, fixed arrays and formula repairs."""
from datetime import datetime
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.worksheet.datavalidation import DataValidation
import xlsxwriter


def dates(folder):
    for year in (1900, 1904):
        with xlsxwriter.Workbook(folder/f"dates-{year}.xlsx", {"date_1904": year == 1904}) as wb:
            wb.set_properties({"created": datetime(2026, 1, 1)})
            ws = wb.add_worksheet("周转")
            fmt = wb.add_format({"num_format": "yyyy-mm-dd"})
            ws.write_row("A1", ["收样日", "完成日", "天数", "复核日"])
            ws.write_datetime("A2", datetime(2024, 2, 26), fmt)
            ws.write_datetime("B2", datetime(2024, 3, 1), fmt)
            ws.write_formula("C2", "=B2-A2", None, 4)
            ws.write_formula("D2", "=B2+2", fmt, 43892 if year == 1904 else 45354)


def dilution(folder):
    with xlsxwriter.Workbook(folder/"dilution.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("浓度")
        ws.write_row("A1", ["读数", "原液浓度", "合计", "稀释倍数"])
        ws.write_column("A2", [20, 13, 0])
        ws.write_number("D2", 2)
        ws.write_array_formula("B2:B4", "{=A2:A4*D2}", None, 40)
        ws.write_formula("C2", "=SUM(B2:B4)", None, 66)


def quality(folder):
    with xlsxwriter.Workbook(folder/"quality.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        src = wb.add_worksheet("A'组 读数")
        src.write_row("A1", ["状态", "数量"])
        src.write_column("A2", ["合格", "复验", "合格", "复验"])
        src.write_column("B2", [5, 7, 12, 1])
        ws = wb.add_worksheet("汇总")
        ws.write_row("A1", ["状态", "数量"])
        ws.write("A2", "合格")
        ws.write_formula("B2", "=SUM('A''组 读数'!B2:B5)", None, 25)


def alarms(folder):
    with xlsxwriter.Workbook(folder/"alarms.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("温控")
        cfg = wb.add_worksheet("参数")
        cfg.hide()
        cfg.write("A1", "阈值")
        cfg.write("A2", 8)
        ws.write_row("A1", ["温度", "超限", "超限次数"])
        for i, temp in enumerate((8, 9, 2), 2):
            ws.write_number(f"A{i}", temp)
            ws.write_formula(f"B{i}", f"=A{i}>'参数'!$A$2", None, 0 if i == 2 else False)
        ws.write_formula("C2", "=COUNTIF(B2:B4,TRUE)", None, 0)


def defect_rate(folder):
    with xlsxwriter.Workbook(folder/"defects.xlsx") as wb:
        wb.set_properties({"created": datetime(2026, 1, 1)})
        ws = wb.add_worksheet("抽检")
        ws.write_row("A1", ["总数", "不合格", "不合格率"])
        ws.write_row("A2", [0, 0])
        ws.write_formula("C2", "=B2/A2", wb.add_format({"num_format": "0.0%"}), "#DIV/0!")


def template(folder):
    wb = Workbook()
    wb.template = True
    ws = wb.active
    ws.title = "验收"
    ws.append(["上限", "实测", "结果", "库区", "超出量", "备注"])
    ws.append([8, 5, None, "甲", None, "冷藏"])
    ws.append([10, 11, None, "乙", None, "复查"])
    ws["A5"] = "签字"
    ws["C1"].comment = Comment("等于上限算通过", "质控")
    validation = DataValidation(type="list", formula1='"甲,乙"')
    ws.add_data_validation(validation)
    validation.add("D2:D3")
    wb.save(folder/"accept.xltx")
