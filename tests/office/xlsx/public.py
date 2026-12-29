"""Read-only local checks for pinned tasks. Never open a calculation engine."""
import argparse
from hashlib import sha256
from math import isclose
from pathlib import Path
import re
from zipfile import ZipFile

from lxml import etree as ET
from openpyxl import load_workbook

INPUTS = {
    "v1": {
        "1_53174_input.xlsx": "6a082504c6aa0303c0c75e3a9c905b4bced5c7b9a8b44e965bc67a387ac6e4d0",
        "2_53174_input.xlsx": "62c0df7bf77f198cd330b6b27ee35ee58af20d147216231a06bdc8e3e4e1aab5",
        "3_53174_input.xlsx": "84e25ed7f106d8ca923ab603e8af39f3ff41733761ef9b7aaf54d94723f90142",
    },
    "v2": {
        "05_01_input.xlsx": "70d7ba7d0df2fa246846acf7aee99e5fb69e9449a33a5e52c593f0cab554ceba",
    },
    "v2-bond": {
        "01_01_input.xlsx": "3e82f50dc6a2f66cfa086b9888e750d5a85583bfb51d466462849fb0ff96c17a",
    },
}


def iterations(sheet):
    intervals = list(sheet.iter_rows(min_row=2, max_row=11, min_col=7, max_col=9, values_only=True))
    for i in range(2, 6):
        date = sheet[f"C{i}"].value
        yield f"A{i}", next((n for n, start, end in intervals if start <= date <= end), "undefined")


def deferred_tax(sheet):
    # Derive the totals from receipts and starting balances, independent of the submitted formulas.
    rate = sheet["I3"].value
    revenue = int(re.search(r"\$(\d+) per year", sheet["B4"].value)[1])
    assets = sum(sheet[f"C{r}"].value for r in range(19, 23))
    liabilities = sum(sheet[f"C{r}"].value for r in range(26, 29))
    yield "C23", assets
    yield "C29", liabilities
    cash, unearned, retained = (sheet[k].value for k in ("C19", "C27", "C32"))
    for col in "DEF":
        receipts, cost = (sheet[col+r].value for r in ("40", "41"))
        pretax, taxable = revenue-cost, receipts-cost
        profit, flow = pretax*(1-rate), taxable*(1-rate)
        cash += flow
        retained += profit
        unearned += receipts-revenue
        rows = {
            10: revenue, 11: cost, 12: pretax, 13: pretax*rate, 14: profit,
            19: cash, 20: unearned*rate, 21: sheet["C21"].value, 22: sheet["C22"].value,
            23: assets+cash+unearned*rate, 26: sheet["C26"].value, 27: unearned, 28: 0,
            29: liabilities+unearned, 32: retained, 33: 0, 42: taxable, 43: taxable*rate,
            48: profit, 49: (revenue-receipts)*rate, 50: receipts-revenue, 51: flow,
        }
        for row, value in rows.items():
            if sheet[f"{col}{row}"].value is None:
                yield f"{col}{row}", value


def bond(sheet):
    # Infer yield by bisection, then value the remaining payments independently
    # at each anniversary. Settlement is included in the sixth period.
    price, coupon, face = (sheet[k].value for k in ("K4", "K5", "K8"))
    def present(rate, years):
        return sum(-coupon/(1+rate)**i for i in range(1, years+1)) + face/(1+rate)**years
    low, high = 0, 1
    for _ in range(60):
        rate = (low+high)/2
        if present(rate, 6) > price:
            low = rate
        else:
            high = rate
    yield "K7", rate
    yield "N3", price
    for i, col in enumerate("CDEFGH"):
        final = i == 5
        yield f"N{i+4}", coupon-(face if final else 0)
        opening, close = present(rate, 6-i), present(rate, 5-i)
        discount = close-opening
        rate_tax = sheet[col+"13"].value
        operating = sheet[col+"5"].value-sheet[col+"6"].value-sheet[col+"8"].value
        loss = price-face if final else 0
        tax = (operating-discount)*rate_tax
        cash_tax = (operating+loss)*rate_tax
        end = 0 if final else close
        rows = {
            7: discount, 9: operating-discount, 10: tax, 11: cash_tax, 12: tax-cash_tax,
            16: opening, 17: end-opening, 18: end, 20: (opening-price)*rate_tax,
            21: cash_tax-tax, 22: 0 if final else (end-price)*rate_tax, 24: 0, 26: 0,
            29: -face if final else 0, 31: price, 32: -price if final else 0,
            33: 0 if final else price, 35: 0, 36: loss, 37: loss,
        }
        for row, value in rows.items():
            if sheet[f"{col}{row}"].value is None:
                yield f"{col}{row}", value


def same(a, b):
    if type(a) in (int, float) and type(b) in (int, float):
        return isclose(a, b, abs_tol=1e-8, rel_tol=0)
    return type(a) is type(b) and a == b


def shared(path):
    # Openpyxl expands shared followers on read. Check group membership on disk.
    with ZipFile(path) as package:
        parser = ET.XMLParser(resolve_entities=False, no_network=True)
        part, = [n for n in package.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
        sheet = ET.fromstring(package.read(part), parser)
        return [(f.getparent().get("r"), f.get("si"), f.get("ref"), f.text)
                for f in sheet.findall('.//{*}f[@t="shared"]')]


def check(version, src, dst, digest, *, changed=False):
    if sha256(src.read_bytes()).hexdigest() != digest:
        raise ValueError(f"{src.name}: unexpected input version")
    before, raw, after, cached = (load_workbook(p, data_only=values, keep_links=False)
                                  for p, values in ((src, False), (src, True), (dst, False), (dst, True)))
    if before.sheetnames != after.sheetnames or dict(before.active.tables.items()) != dict(after.active.tables.items()):
        raise ValueError(f"{src.name}: changed sheets or tables")
    if version == "v1" and shared(src) != shared(dst):
        raise ValueError(f"{dst.name}: changed shared formulas")
    if version == "v2-bond":
        note = after.active["B7"].comment
        if not note or note.text != before.active["B7"].comment.text:
            raise ValueError(f"{dst.name}: lost source comment")
    if changed:
        key, value = {"v1": ("C2", raw.active["H11"].value), "v2": ("I3", 0.25),
                      "v2-bond": ("K4", 23100)}[version]
        before.active[key] = raw.active[key] = value
    judge = {"v1": iterations, "v2": deferred_tax, "v2-bond": bond}[version]
    expected = dict(judge(raw.active))
    errors = []
    for row in before.active.iter_rows():
        for cell in row:
            key = cell.coordinate
            result = after.active[key]
            if key in expected:
                if result.data_type != "f" or not same(cached.active[key].value, expected[key]):
                    errors.append(key)
            elif not same(cell.value, result.value) or not same(raw.active[key].value, cached.active[key].value):
                errors.append(key)
    if errors:
        raise ValueError(f"{src.name}: check {', '.join(errors)}")
    print(f"{version} {dst.name}: {len(expected)} targets and source cells OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=INPUTS)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("outputs", type=Path)
    parser.add_argument("--changed", action="store_true", help="also check <stem>.changed.xlsx sensitivity copies")
    args = parser.parse_args()
    try:
        for name, digest in INPUTS[args.version].items():
            check(args.version, args.inputs/name, args.outputs/name, digest)
            if args.changed:
                dst = args.outputs/(Path(name).stem+".changed.xlsx")
                check(args.version, args.inputs/name, dst, digest, changed=True)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
