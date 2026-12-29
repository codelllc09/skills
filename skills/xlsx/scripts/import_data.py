"""Convert a rectangular CSV/TSV with headers to XLSX. Text stays literal by default."""
import argparse
import csv
from decimal import Decimal, InvalidOperation
from itertools import zip_longest
import json
from math import isfinite
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter
import xlsxwriter
from xlsxwriter.exceptions import XlsxWriterException
from xlsxwriter.worksheet import Worksheet

from text_runs import decode_text, encode_text


class LiteralSheet(Worksheet):
    # In constant-memory mode the pinned writer escapes inline strings here.
    # Its default pattern misses the second code in e.g. _x0041_x0042_.
    _escape_control_characters = staticmethod(encode_text)


def convert(text, numeric, address):
    if not text:
        return None
    if len(text) > 32767:
        raise ValueError(f"{address}: string exceeds 32767 characters")
    if not numeric:
        return text
    if not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", text):
        raise ValueError(f"{address}: expected a decimal number")
    try:
        value = Decimal(text)
        if value.is_finite() and len(value.as_tuple().digits) <= 15:
            number = float(value)
            if isfinite(number) and Decimal(str(number)) == value:
                return number
    except (InvalidOperation, OverflowError):
        pass
    raise ValueError(f"{address}: expected a finite number with at most 15 digits; keep identifiers as text")


def records(args):
    delimiter = {".csv": ",", ".tsv": "\t"}[args.source.suffix.lower()]
    with args.source.open(encoding=args.encoding, newline="") as stream:
        rows = csv.reader(stream, delimiter=delimiter, strict=True)
        header = next(rows, [])
        if not 1 <= len(header) <= 16384:
            raise ValueError("expected a header row with 1 to 16384 columns")
        if any(header.count(key) != 1 for key in args.number):
            raise ValueError("each numeric column must match one unique header")
        indices = {header.index(key) for key in args.number}
        yield [convert(v, False, get_column_letter(i+1)+"1") for i, v in enumerate(header)]
        for n, row in enumerate(rows, 2):
            if n > 1048576 or len(row) != len(header):
                raise ValueError(f"row {n}: outside sheet bounds or wrong field count")
            yield [convert(v, i in indices, get_column_letter(i+1)+str(n)) for i, v in enumerate(row)]


def write(args, draft):
    options = dict(constant_memory=True, strings_to_formulas=False, strings_to_urls=False, tmpdir=str(draft.parent))
    with xlsxwriter.Workbook(draft, options) as book:
        ws = book.add_worksheet(args.sheet, worksheet_class=LiteralSheet)
        head = book.add_format({"bold": True, "font_color": "#FFFFFF", "bg_color": "#164152"})
        blank = book.add_format()
        ws.freeze_panes(1, 0)
        for i, row in enumerate(records(args)):
            if not i:
                ws.set_column(0, len(row)-1, 24)
            for j, value in enumerate(row):
                if value is None:
                    # Materialize blank fields, including completely empty records.
                    code = ws.write_blank(i, j, None, head if not i else blank)
                elif isinstance(value, str):
                    code = ws.write_string(i, j, value, head if not i else None)
                else:
                    code = ws.write_number(i, j, value)
                if code:
                    raise ValueError(f"{get_column_letter(j+1)}{i+1}: writer returned {code}")


def verify(args, draft):
    book = load_workbook(draft, read_only=True, data_only=False, keep_links=False)
    try:
        rows = book[args.sheet].iter_rows()
        for n, (expected, actual) in enumerate(zip_longest(records(args), rows), 1):
            if expected is None or actual is None or len(expected) != len(actual):
                raise ValueError(f"row {n}: output size changed")
            for i, (want, cell) in enumerate(zip(expected, actual), 1):
                value = decode_text(cell.value) if isinstance(cell.value, str) else cell.value
                if cell.data_type in ("f", "e", "b") or value != want:
                    raise ValueError(f"{get_column_letter(i)}{n}: value changed during conversion")
        return {"sheet": args.sheet, "records": n-1, "columns": len(expected)}
    finally:
        book.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--number", action="append", default=[], metavar="HEADER")
    parser.add_argument("--sheet", default="数据")
    parser.add_argument("--encoding", default="utf-8-sig")
    args = parser.parse_args()
    if args.source.suffix.lower() not in (".csv", ".tsv") or args.output.suffix.lower() != ".xlsx":
        parser.error("use a CSV or TSV input and a new XLSX output")
    if args.output.exists():
        raise ValueError("choose a new output path")
    with TemporaryDirectory() as tmp:
        draft = Path(tmp)/"import.xlsx"
        write(args, draft)
        result = verify(args, draft)
        with draft.open("rb") as src, args.output.open("xb") as dst:
            try:
                shutil.copyfileobj(src, dst)
                dst.flush()
            except BaseException:
                dst.close()
                args.output.unlink(missing_ok=True)
                raise
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (csv.Error, LookupError, OSError, ValueError, XlsxWriterException) as exc:
        raise SystemExit(str(exc)) from None
