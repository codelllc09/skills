"""Refresh selected fields in a private copy through Windows desktop Word."""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

from format_checks import fields
from native import Parts
from package_io import check_conversion, editable, save, xml
from review import MAIN, W
from sections import require_untracked, settings
from validate_docx import audit

# Do not execute arbitrary instructions or external data sources when paginating.
SAFE = set("TOC INDEX XE TC PAGEREF REF NOTEREF SEQ PAGE NUMPAGES SECTION SECTIONPAGES STYLEREF "
           "HYPERLINK CITATION BIBLIOGRAPHY".split())
META = "docProps/core.xml"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def preflight(package):
    editable(package)
    check_conversion(package)
    require_untracked(settings(Parts(package))[1])
    kinds = Counter()
    entries = []
    for name in package.namelist():
        if name.casefold().endswith((".bin", ".vba", ".docm", ".xlsm", ".exe")):
            raise ValueError("active or binary parts require manual review")
        if not name.startswith("word/") or not name.endswith(".xml"):
            continue
        root = xml(package, name)
        if next(root.iter(*(W+n for n in ("ins", "del", "moveFrom", "moveTo", "altChunk", "object",
                                          "control", "dataBinding", "mailMerge", "sectPrChange",
                                          "pPrChange", "rPrChange", "documentProtection"))), None) is not None:
            raise ValueError("use a clean, unprotected document without linked controls")
        for item in fields(root):
            if item.kind not in SAFE:
                raise ValueError("unsupported field: "+item.kind)
            if item.start.get(W+"fldLock") in ("1", "on", "true"):
                raise ValueError("locked field: "+item.kind)
            if item.kind == "CITATION":
                from source_list import citation
                entries.extend(citation(item.code, strict=False)[0])
            kinds[item.kind] += 1
    if entries or kinds["BIBLIOGRAPHY"]:
        from citations import sources
        _, root, records = sources(Parts(package))
        if not re.fullmatch(r"[\\/]?[A-Za-z0-9_-]+\.xsl", root.get("SelectedStyle", ""), re.I):
            raise ValueError("expected a local bibliography style name")
        if any(key not in records for key in entries):
            raise ValueError("citation is missing from the current document's source list")
    return kinds


def chart_layout(package):
    signs = Counter()
    for path in package.namelist():
        if path.startswith("word/charts/") and path.endswith(".xml"):
            root = xml(package, path)
            for group in root.iter(C+"barChart", C+"lineChart", C+"pieChart"):
                varying = group.find(C+"varyColors")
                enabled = varying is not None and varying.get("val", "1") in {"1", "true", "on"}
                signs[path, group.tag, enabled] += 1
            for axis in root.iter(*(C+k for k in ("catAx", "valAx", "dateAx", "serAx"))):
                deleted = axis.find(C+"delete")
                hidden = deleted is not None and deleted.get("val", "1") in {"1", "true", "on"}
                signs[path, axis.tag, hidden] += 1
            for node in root.iter(C+"legend", C+"title"):
                overlay = node.find(C+"overlay")
                active = overlay is not None and overlay.get("val", "1") in {"1", "true", "on"}
                signs[path, node.tag, active] += 1
    return signs


def bibliography_table(table):
    """Word can typeset numbered references as a two-column label/text table."""
    rows = table.findall(W+"tr")
    if not rows:
        return False
    for row in rows:
        cells = row.findall(W+"tc")
        if len(cells) != 2 or any(not "".join(t.text or "" for t in c.iter(W+"t")).strip() for c in cells):
            return False
    return True


def signature(package):
    """Compare body text outside calculated results and key document objects across the round trip."""
    root = xml(package, MAIN)
    top = {f.start: f for f in fields(root) if not f.depth}
    tokens = []
    depth = 0
    bibliography = result = False
    generated = set()
    for e in root.iter(W+"fldChar", W+"t", W+"tab", W+"br", W+"tbl"):
        if e.tag == W+"fldChar":
            kind = e.get(W+"fldCharType")
            if kind == "begin":
                if not depth:
                    bibliography = e in top and top[e].kind == "BIBLIOGRAPHY"
                depth += 1
            elif kind == "separate" and depth == 1:
                result = bibliography
            elif kind == "end":
                depth -= 1
                if not depth:
                    result = False
        elif e.tag == W+"tbl":
            if depth == 1 and result:
                if not bibliography_table(e):
                    raise ValueError("unexpected bibliography table")
                generated.add(e)
        elif not depth and next(e.iterancestors(W+"fldSimple"), None) is None:
            if e.tag == W+"t":
                tokens.append(e.text or "")
            elif e.getparent().tag == W+"r":
                tokens.append("\t" if e.tag == W+"tab" else "\n")
    if depth:
        raise ValueError("unbalanced body fields")
    keep = {W+n for n in ("sectPr", "tbl", "drawing", "footnoteReference", "endnoteReference", "commentReference")}
    keep.add("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath")
    anchors = {b.get(W+"name", "") for b in root.iter(W+"bookmarkStart") if not b.get(W+"name", "").startswith("_")}
    counts = Counter(n.tag for n in root.iter() if n.tag in keep and n not in generated)
    # Ignore whitespace between switches, preserve quoted text, order and field arguments.
    codes = tuple(tuple(re.findall(r'"(?:[^"\\]|\\.)*"|\S+', f.code)) for f in top.values())
    return "".join(tokens), counts, anchors, codes, chart_layout(package)


@contextmanager
def new_word():
    if sys.platform != "win32":
        raise ValueError("requires Windows desktop Word in an interactive session")
    import psutil
    import win32com.client
    import win32ts

    session = win32ts.ProcessIdToSessionId(os.getpid())
    if not session:
        raise ValueError("use an interactive Windows desktop session")
    def instances():
        return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").upper() == "WINWORD.EXE"]
    if instances():
        raise ValueError("Word is already in use; existing sessions are left untouched")
    started = time.time()
    word = win32com.client.DispatchEx("Word.Application")
    processes = instances()
    if (len(processes) != 1 or processes[0].create_time() < started-1
            or win32ts.ProcessIdToSessionId(processes[0].pid) != session
            or not any(a.casefold() in {"/automation", "-automation", "/embedding", "-embedding"}
                       for a in processes[0].cmdline()) or word.Visible or word.Documents.Count):
        raise ValueError("cannot establish exclusive ownership of a new Word instance")
    try:
        word.DisplayAlerts = 0
        word.AutomationSecurity = 3
        yield word
    finally:
        if word.Visible or word.Documents.Count:
            raise ValueError("unexpected document or window, refusing to quit Word")
        word.Quit(SaveChanges=0)
        processes[0].wait(timeout=30)


def confirm_private_copy(word, doc, paths):
    if word.Visible or word.Documents.Count != 1:
        raise ValueError("unexpected window or document count, leaving Word untouched")
    actual = Path(doc.FullName)
    if not any(p.is_file() and actual.samefile(p) for p in paths):
        raise ValueError("unexpected document, leaving the window untouched")


@contextmanager
def opened(word, path, read_only, *, saved_as=None):
    if word.Visible or word.Documents.Count:
        raise ValueError("Word became busy before opening the working copy")
    doc = word.Documents.Open(str(path), ConfirmConversions=False, ReadOnly=read_only, AddToRecentFiles=False,
                              OpenAndRepair=False, Visible=False)
    if doc is None:
        raise ValueError("Word did not open the working copy")
    confirm_private_copy(word, doc, (path,))
    try:
        if not read_only and doc.ReadOnly:
            raise ValueError("read-only working copy")
        yield doc
    finally:
        # SaveAs2 changes the open document's identity. Never close an unrelated window.
        confirm_private_copy(word, doc, (path, saved_as) if saved_as else (path,))
        doc.Close(SaveChanges=0)


def reference_pass(doc, targets):
    count = 0
    for i in range(1, doc.Fields.Count+1):
        field = doc.Fields(i)
        code = field.Code.Text.strip().split(maxsplit=1)
        if code and code[0].upper() in targets:
            if field.Locked or not field.Update():
                raise ValueError("locked field or update failed: "+code[0])
            count += 1
    return count


def calculate(doc, args):
    if args.toc and not doc.TablesOfContents.Count:
        raise ValueError("no table of contents")
    if args.index and not doc.Indexes.Count:
        raise ValueError("no index")
    refs = 0
    if args.bibliography:
        refs += reference_pass(doc, {"CITATION"})
        refs += reference_pass(doc, {"BIBLIOGRAPHY"})
        if not refs:
            raise ValueError("no bibliography or citation fields")
    if args.references:
        refs += reference_pass(doc, {"SEQ"})
        refs += reference_pass(doc, {"REF", "NOTEREF"})
    doc.Repaginate()
    if args.toc:
        for i in range(1, doc.TablesOfContents.Count+1):
            doc.TablesOfContents(i).Update()
    if args.index:
        for i in range(1, doc.Indexes.Count+1):
            doc.Indexes(i).Update()
    for _ in range(2):
        doc.Repaginate()
        if args.references:
            reference_pass(doc, {"REF", "NOTEREF", "PAGEREF", "PAGE", "NUMPAGES", "SECTIONPAGES"})
        if args.toc:
            for i in range(1, doc.TablesOfContents.Count+1):
                doc.TablesOfContents(i).UpdatePageNumbers()
    doc.Repaginate()
    if args.references:
        refs += sum(1 for i in range(1, doc.Fields.Count+1)
                    if doc.Fields(i).Code.Text.strip().upper().startswith("PAGEREF "))
    return refs


def observe(doc):
    doc.Repaginate()
    starts = []
    for i in range(1, doc.Sections.Count+1):
        start = doc.Sections(i).Range.Start
        cursor = doc.Range(start, start)
        starts.append(dict(physical=cursor.Information(3), numbered=cursor.Information(1)))
    return dict(pages=doc.ComputeStatistics(2), sections=starts, tables_of_contents=doc.TablesOfContents.Count,
                indexes=doc.Indexes.Count)


def refresh(source, output, args):
    if source.suffix.lower() != ".docx" or output.suffix.lower() != ".docx":
        raise ValueError("choose a DOCX source and a new DOCX output")
    if args.pdf and args.pdf.suffix.lower() != ".pdf":
        raise ValueError("choose a new PDF output")
    for dest in (output, args.pdf):
        if dest and (dest.exists() or dest.is_symlink() or not dest.parent.is_dir()):
            raise ValueError("choose unused output names in existing folders")
    stamp = digest(source)
    with TemporaryDirectory(prefix="docx-fields-") as work:
        folder = Path(work).resolve()
        copy = folder/"working.docx"
        updated = folder/"calculated.docx"
        preview = folder/"preview.pdf"
        shutil.copyfile(source, copy)
        if digest(copy) != stamp:
            raise ValueError("input changed while copying")
        with ZipFile(copy) as z:
            preflight(z)
            original = signature(z)
            metadata = z.read(META) if META in z.namelist() else None
        baseline = Counter(audit(copy)[0])
        with new_word() as word:
            with opened(word, copy, False, saved_as=updated) as doc:
                refs = calculate(doc, args)
                first = observe(doc)
                confirm_private_copy(word, doc, (copy,))
                doc.SaveAs2(str(updated), FileFormat=12, AddToRecentFiles=False)
            with opened(word, updated, True) as reopened:
                result = observe(reopened)
                if first != result:
                    raise ValueError("pagination or directory count changed after reopening")
                if args.pdf:
                    confirm_private_copy(word, reopened, (updated,))
                    reopened.ExportAsFixedFormat(str(preview), 17, OpenAfterExport=False, IncludeDocProps=False)
            result.update(word=str(word.Build), references=refs)
        if digest(source) != stamp:
            raise ValueError("source changed during refresh")
        if Counter(audit(updated)[0])-baseline:
            raise ValueError("new package issues after Word refresh")
        with ZipFile(updated) as z:
            current = signature(z)
            if current[-1] != original[-1]:
                raise ValueError("chart axis visibility, colors or title/legend overlay changed during refresh")
            if current != original:
                raise ValueError("body text, fields, named bookmarks or object counts changed during refresh")
            if args.pdf and (not preview.exists() or not preview.stat().st_size):
                raise ValueError("no PDF preview")
            # Keep authorship and existing metadata instead of exposing the local Office identity.
            changes = {}
            if metadata is not None:
                changes[META] = metadata
            elif META in z.namelist():
                core = xml(z, META)
                core.clear()
                changes[META] = core
            if args.pdf:
                with args.pdf.open("xb") as dest:
                    try:
                        with preview.open("rb") as f:
                            shutil.copyfileobj(f, dest)
                        dest.flush()
                        save(z, output, changes)
                    except BaseException:
                        dest.close()
                        args.pdf.unlink(missing_ok=True)
                        raise
            else:
                save(z, output, changes)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--toc", action="store_true", help="rebuild tables of contents and update page numbers")
    parser.add_argument("--index", action="store_true", help="update indexes")
    parser.add_argument("--references", action="store_true", help="update body sequence and cross-reference fields")
    parser.add_argument("--bibliography", action="store_true", help="refresh citations and bibliography from document sources")
    parser.add_argument("--pdf", type=Path, help="also export the reopened copy")
    args = parser.parse_args()
    try:
        print(json.dumps(refresh(args.source, args.output, args), ensure_ascii=False))
    except Exception as exc:
        raise SystemExit(f"{type(exc).__name__}: {exc}") from None


if __name__ == "__main__":
    main()
