"""Check declared sums in native tables. Never guess subtotals from their labels."""
from decimal import Decimal, localcontext
import json
import re
import unicodedata


def number(value):
    value = unicodedata.normalize("NFKC", value).replace("−", "-").strip()
    if not re.fullmatch(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?%?", value):
        raise ValueError("expected a plain number or percentage in the selected table cells")
    return Decimal(value.rstrip("%").replace(",", "")), value.endswith("%")


def load_rules(path, count, selected):
    rules = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rules, list) or not rules:
        raise ValueError("expected a nonempty list of table checks")
    keys = {"slide", "shape", "rows", "total", "columns"}
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != keys:
            raise ValueError("expected slide, shape, rows, total and columns")
        for key in ("slide", "shape", "rows", "total", "columns"):
            items = rule[key] if key in ("rows", "columns") else [rule[key]]
            if not isinstance(items, list) or not items or any(type(n) is not int or n < 1 for n in items) or (
                    len(set(items)) != len(items)):
                raise ValueError(f"{key}: use distinct positive integers")
        if rule["total"] in rule["rows"] or rule["slide"] > count or selected and rule["slide"] != selected:
            raise ValueError("invalid total row or slide outside selection")
    return rules


def flatten(objects):
    for obj in objects:
        yield obj
        yield from flatten(obj.get("children", []))


def table_issues(rules, slide, objects):
    for rule in rules:
        if rule["slide"] != slide:
            continue
        sid = rule["shape"]
        selected = [s for s in flatten(objects) if s["id"] == sid and "rows" in s]
        if len(selected) != 1:
            raise ValueError(f"slide {slide}: expected one table with shape ID {sid}")
        rows = selected[0]["rows"]
        for col in rule["columns"]:
            try:
                values = [number(rows[r-1][col-1]) for r in [*rule["rows"], rule["total"]]]
            except (IndexError, ValueError) as exc:
                raise ValueError(f"slide {slide}, table {sid}, column {col}: check cell coordinates and numbers") from exc
            if len({pct for _, pct in values}) != 1:
                raise ValueError(f"slide {slide}, table {sid}, column {col}: mixed units")
            with localcontext() as ctx:
                ctx.prec = max(len(str(abs(x))) for x, _ in values) * 2 + len(str(len(values))) + 4
                expected = sum(x for x, _ in values[:-1])
            if expected != values[-1][0]:
                yield ["total mismatch", sid, rule["total"], col, str(expected), str(values[-1][0])]
