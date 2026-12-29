"""Read-only verification of the final state requested by a spot edit."""
from itertools import groupby

from format_checks import A
from format_diff import collect, differences, record
from package_io import dump, editable, parse, relpath, xml


def run_style(node):
    if node.tag == A+"r" and len(node) and node[-1].tag == A+"t" and not len(node[-1]):
        return dict(node.attrib), [normalized(n) for n in node[:-1]], dict(node[-1].attrib)


def normalized(node):
    # Ignore indentation, prefixes and adjacent splits with identical properties.
    children = []
    for style, group in groupby(node, run_style):
        if style is None:
            children.extend(normalized(child) for child in group if isinstance(child.tag, str))
        else:
            children.append((A+"r", style, "".join(r[-1].text or "" for r in group)))
    value = node.text or ""
    if node.tag != A+"t" and not value.strip():
        value = ""
    return node.tag, dict(node.attrib), value, children


def inventory(package):
    return {i.filename: (i.file_size, i.CRC) for i in package.infolist() if not i.is_dir()}


def links(parts, path):
    if path in parts:
        return {r.get("Id"): (r.get("Type"), r.get("TargetMode"), r.get("Target")) for r in parts[path]}


def verify(parts, saved, targets):
    """Check the edited parts, screening the rest via the two ZIP directories."""
    original, planned = parts.package, parts.changes
    editable(original)
    editable(saved)
    left, right = inventory(original), inventory(saved)
    other = sorted(n for n in (left.keys() | right.keys()) - planned.keys() if left.get(n) != right.get(n))
    mismatch, before, after = [], {}, {}
    report = dict(checked_slides=sorted({n for n, _ in targets.values()}),
                  mismatched_parts=mismatch, other_parts=other, details=[])
    for path, wanted in planned.items():
        before[path] = xml(original, path)
        if path not in right:
            mismatch.append(path)
            continue
        data = saved.read(path)
        if data == dump(wanted):
            actual = wanted
        else:
            actual = parse(data)
            if normalized(actual) != normalized(wanted):
                mismatch.append(path)
        after[path] = actual
    for path, (page, layer) in targets.items():
        if path not in after:
            continue
        rels = relpath(path)
        left = collect(before[path], layer, links=links(before, rels))
        expected = collect(planned[path], layer, links=links(planned, rels))
        if after[path] is planned[path] and after.get(rels) is planned.get(rels):
            right = expected
        else:
            right = collect(after[path], layer, links=links(after, rels))
        for item in differences(left, right, expected):
            record(report, "details", page, item)
    report["verified"] = not (other or mismatch)
    if mismatch or other:
        pages = {path: page for path, (page, _) in targets.items()}
        for n in range(1, len(parts.ids)+1):
            pages[parts.slide_path(n)] = n
        pages.update({relpath(p): n for p, n in pages.items()})
        if set(other + mismatch) - pages.keys():
            report["review_deck"] = True
        else:
            report["review_slides"] = sorted({pages[p] for p in mismatch + other})
    return report
