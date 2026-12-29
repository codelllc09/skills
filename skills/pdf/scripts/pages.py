"""Read PDF pages, render form appearances, assemble pages or fill AcroForms."""
import argparse
from contextlib import ExitStack
from io import BytesIO
import json
import logging
import math
import os
from pathlib import Path
import re

from forms import (
    ensure_field_version, fit_line, get, has_form, index, print_enabled, readback_pages, reconnect,
    shared_appearances, signature_markers, snapshot, states, verify, visibility_issue, write_native,
)


def selection(spec, count):
    if not spec:
        return list(range(count))
    pages = []
    for token in spec.split(","):
        m = re.fullmatch(r"([1-9]\d*)(?:-([1-9]\d*))?", token.strip())
        if not m:
            raise ValueError("use one-based pages like 3,1-2")
        a, b = int(m[1]), int(m[2] or m[1])
        if not a <= b <= count:
            raise ValueError(f"invalid range {token} for {count} pages")
        pages.extend(range(a-1, b))
    return pages


def read(path, *, editing=False):
    from pypdf import PdfReader
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError("encrypted PDF: open a permitted working copy with its password first")
    if editing and signature_markers(reader):
        raise ValueError("PDF has signature markers; use a dedicated editor")
    return reader


def read_plan(path):
    def unique(pairs):
        item = dict(pairs)
        if len(item) != len(pairs):
            raise ValueError("duplicate JSON key; specify each field or property once")
        return item

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def fields(records, selected=None):
    for name, item in records.items():
        if selected is None or any(n in selected for n, _ in item.widgets):
            yield name, item.describe()


def xfa(reader):
    return get(get(reader.root_object, "/AcroForm", {}), "/XFA") is not None


def encode(writer, expected_pages, *, prune=False):
    if prune:
        # Replaced appearances and detached field parents can survive serialization.
        # Preserve distinct live widgets even when their streams happen to match.
        writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    buf = BytesIO()
    writer.write(buf)
    buf.seek(0)
    check = read(buf)
    if len(check.pages) != expected_pages:
        raise ValueError("page count changed")
    return buf, check


def save(writer, args, expected_pages, *, review=None, static=False, proof_pages=None):
    buf, check = encode(writer, expected_pages, prune=getattr(args, "final", False) and not static)
    if review:
        review(check)
    if static:
        from typeset import flatten
        flatten(writer)
        buf, check = encode(writer, expected_pages, prune=True)
        if has_form(check):
            raise ValueError("form field remains after flattening")
    # Render the checked bytes, including any flattening. Only undo paths created here.
    with ExitStack() as rollback:
        if getattr(args, "proof", None):
            if args.proof.resolve().is_relative_to(args.output.resolve()):
                raise ValueError("proof directory conflicts with PDF output path")
            if args.output.exists():
                raise FileExistsError(f"output already exists: {args.output}")
            args.proof.mkdir(mode=0o700, parents=True)
            rollback.callback(args.proof.rmdir)
            for n, image in images(buf, args.dpi, selected=proof_pages):
                path = args.proof / f"page-{n:04}.png"
                with path.open("xb") as f:
                    rollback.callback(path.unlink, missing_ok=True)
                    image.save(f, format="PNG")
        with args.output.open("xb") as f:
            rollback.callback(args.output.unlink, missing_ok=True)
            f.write(buf.getbuffer())
        rollback.pop_all()


def editable_fields(reader):
    original = index(reader)
    if xfa(reader) or any(row.kind == "/Sig" for row in original.values()):
        raise ValueError("use a dedicated editor for XFA or signature forms")
    return original


def fill(args):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject
    reader = read(args.source, editing=True)
    original = editable_fields(reader)
    # Names, ownership and actions can affect other fields even for a local edit.
    for name, item in original.items():
        if item.issues or not (item.linked or item.recoverable):
            raise ValueError(f"{name}: "+", ".join(item.issues or ["unresolved widget"]))
    values = read_plan(args.values)
    if not isinstance(values, dict) or not values:
        raise ValueError("expected a nonempty JSON object mapping field names to values")
    available = {k: original[k].describe() for k in values if k in original}
    for name, value in values.items():
        f = available.get(name)
        if not f or f["readonly"] or f["type"] not in ("/Tx", "/Btn", "/Ch") or not f["pages"]:
            raise ValueError(f"unknown, unsupported or read-only field: {name}")
        if isinstance(value, list) and f.get("multi_select"):
            if not value or not all(isinstance(v, str) for v in value):
                raise ValueError(f"invalid option list for {name}")
            selected = set(value)
            ordered = [v for v in f["options"] if v in selected]
            if len(ordered) != len(value):
                raise ValueError(f"invalid option for {name}")
            values[name] = ordered[0] if len(ordered) == 1 else ordered
            continue
        if not isinstance(value, str) or (f["max_length"] and len(value) > f["max_length"]):
            raise ValueError(f"invalid text or length for {name}")
        if f["type"] != "/Tx" and value not in f["options"]:
            raise ValueError(f"invalid option for {name}")
    # Some writers match both the full name and its last component. Avoid
    # updating dept.code while filling an unrelated top-level field called code.
    shadowed = {k.rsplit(".", 1)[1] for k in original if "." in k}
    custom = {k: v for k, v in values.items() if original[k].kind != "/Tx" or
              args.font or original[k].flags & (4096 | 16777216) or "." in k or k in shadowed}
    ordinary = {k: v for k, v in values.items() if k not in custom}
    sizes = [(k, i, style) for k, v in ordinary.items() for i, style in fit_line(reader, original[k], v)]
    shared = shared_appearances(original, ordinary)
    # Custom appearances disable viewer regeneration for the entire document.
    # A simple text edit can preserve it and leave unrelated pages alone.
    regenerate = get(get(reader.root_object, "/AcroForm", {}), "/NeedAppearances")
    fixed = bool(custom or sizes)
    final = args.final or args.flatten or (fixed and getattr(regenerate, "value", False))
    selected = None if final else readback_pages(original, values)
    untouched = {k: snapshot(row) for k, row in original.items() if k not in values and
                 (selected is None or any(n in selected for n, _ in row.widgets))}

    def review(doc):
        verify(doc, values, untouched, final=final, pages=selected)
        if args.final or args.flatten:
            disabled = {n for row in original.values() for n, w in row.widgets if not print_enabled(w)}
            if disabled:
                message = "widget printing disabled on pages " + ", ".join(map(str, sorted(disabled)))
                if args.flatten:
                    raise ValueError(message + "; cannot flatten screen-only content")
                logging.warning("%s; review before printing", message)

    writer = PdfWriter(clone_from=reader, keep_initial_header=True)
    items = index(writer, selected=selected)
    reconnect(writer, items, values)
    for name, i in shared:
        widget = items[name].widgets[i][1]
        ap = DictionaryObject(widget["/AP"])
        ap[NameObject("/N")] = ap["/N"].clone(writer, force_duplicate=True).indirect_reference
        widget[NameObject("/AP")] = ap
    for name, i, style in sizes:
        widget = items[name].widgets[i][1]
        widget[NameObject("/DA")] = TextStringObject(style)

    # A font warning can include private text and still yield a valid /V with a broken appearance.
    class FormWarnings(logging.Handler):
        def emit(self, record):
            raise ValueError("form appearance warning: check font coverage and field settings")

    logger = logging.getLogger("pypdf")
    guard = FormWarnings(logging.WARNING)
    logger.addHandler(guard)
    try:
        if ordinary:
            write_native(writer, items, ordinary, final)
        if custom:
            from typeset import custom_fields
            custom_fields(writer, items, custom, args.font)
    finally:
        logger.removeHandler(guard)
    if not args.flatten:
        ensure_field_version(writer, items.values() if args.final else (items[k] for k in values))
    proof_pages = None
    if args.proof and not final:
        proof_pages = sorted({n-1 for field in available.values() for n in field["pages"]})
    save(writer, args, len(reader.pages), review=review, static=args.flatten, proof_pages=proof_pages)


def rotate(args):
    """Turn selected pages inside a complete copy, preserving the catalog."""
    from pypdf import PdfWriter
    reader = read(args.source, editing=True)
    turns = {i: (reader.pages[i].rotation + args.degrees) % 360
             for i in selection(args.pages, len(reader.pages))}
    fields = editable_fields(reader)
    affected = {k: snapshot(row) for k, row in fields.items() if any(n-1 in turns for n, _ in row.widgets)}
    writer = PdfWriter(clone_from=reader, keep_initial_header=True)
    for i, angle in turns.items():
        writer.pages[i].rotation = angle

    def review(doc):
        for i, angle in turns.items():
            if doc.pages[i].rotation != angle or doc.pages[i].cropbox != reader.pages[i].cropbox:
                raise ValueError(f"page {i+1}: rotation or crop changed unexpectedly")
        if affected:
            verify(doc, {}, affected, final=False, pages=readback_pages(fields, affected))

    save(writer, args, len(reader.pages), review=review)


def assemble(args):
    from pypdf import PdfWriter
    writer = PdfWriter()
    count = 0
    for source in args.sources:
        reader = read(source, editing=True)
        if has_form(reader):
            raise ValueError("page assembly is for static PDFs; handle form fields separately")
        pages = selection(args.pages, len(reader.pages))
        writer.append(reader, pages=pages)
        # Appending pages retains the source header, but discards its catalog.
        version = str(get(reader.root_object, "/Version", ""))
        if re.fullmatch(r"/[12]\.\d", version):
            writer.pdf_header = max(writer.pdf_header, "%PDF-"+version[1:])
        count += len(pages)
    if args.rotate:
        for page in writer.pages:
            page.rotation += args.rotate
    save(writer, args, count)


def images(source, dpi, spec=None, *, selected=None):
    import pypdfium2 as pdfium
    if not 36 <= dpi <= 600:
        raise ValueError("dpi must be between 36 and 600")
    try:
        doc = pdfium.PdfDocument(source)
    except pdfium.PdfiumError as exc:
        raise ValueError(f"cannot render PDF: {exc}") from None
    with doc:
        doc.init_forms()
        pages = selection(spec, len(doc)) if selected is None else selected
        for i in dict.fromkeys(pages):
            page = doc[i]
            scale = dpi / 72
            w, h = page.get_size()
            if math.ceil(w * scale) * math.ceil(h * scale) > 32_000_000:
                raise ValueError("large page: use a lower --dpi")
            bitmap = page.render(scale=scale)
            image = bitmap.to_pil()
            try:
                yield i+1, image
            finally:
                image.close()
                bitmap.close()
                page.close()


def output_images(args, selected=None):
    # Invalid selections must not leave a directory that blocks a retry.
    for i, frame in enumerate(images(args.source, args.dpi, args.pages, selected=selected)):
        if i == 0:
            args.directory.mkdir(parents=True, exist_ok=False)
        yield frame


def preview(args):
    from placement import display_box, draw_grid, draw_marks, entries_by_page, sheet, visible
    reader = read(args.source)
    chosen = selection(args.pages, len(reader.pages))
    marks = {i: [] for i in chosen}
    skipped = {}
    if args.boxes:
        if has_form(reader):
            raise ValueError("omit --boxes to preview form widgets")
        items = read_plan(args.boxes)
        for n, entries in entries_by_page(reader, items, {i+1 for i in chosen}).items():
            marks[n-1] = [dict(box=list(map(float, e["box"]))) for e in entries]
    else:
        for name, record in index(reader).items():
            for n, widget in record.widgets:
                if n-1 in marks:
                    page = reader.pages[n-1]
                    if issue := visibility_issue(page, widget):
                        skipped.setdefault(n-1, []).append(dict(field=name, issue=issue))
                        continue
                    box = display_box(widget["/Rect"], visible(page), page.rotation)
                    marks[n-1].append(dict(field=name, options=states(widget), box=box,
                                           print_enabled=print_enabled(widget)))
    selected = [i for i in marks if marks[i] or args.grid]
    for i in skipped:
        if not marks[i] and not args.grid:
            emit(dict(page=i+1, boxes=[], skipped=skipped[i]))
    if not selected:
        raise ValueError("no visible widgets or boxes on selected pages; use --boxes for static PDFs")
    for number, image in output_images(args, selected):
        width, height, _ = sheet(reader.pages[number-1])
        boxes = marks[number-1]
        info = dict(page=number, size=[width, height], boxes=boxes, skipped=skipped.get(number-1, []))
        if boxes:
            draw_marks(image, width, height, boxes)
        path = args.directory / f"page-{number:04}.png"
        if args.grid:
            grid, origin = draw_grid(image, width, height)
            info.update(origin_px=origin, page_px=image.size)
            with grid:
                grid.save(path)
        else:
            image.save(path)
        emit(info)


def ocr(args):
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    try:
        import tesserocr
    except ImportError:
        raise ValueError("OCR requires uv run --extra ocr and matching local language data") from None
    if not re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*", args.lang):
        raise ValueError("specify a language such as chi_sim+eng")
    path = args.tessdata or os.environ.get("TESSDATA_PREFIX")
    if path:
        for code in args.lang.split("+"):
            if not (Path(path)/(code+".traineddata")).is_file():
                raise ValueError("missing language data: "+code)
    options = {"path": str(path)} if path else {}
    try:
        engine = tesserocr.PyTessBaseAPI(lang=args.lang, **options)
    except RuntimeError:
        raise ValueError("OCR initialization failed; check --lang and --tessdata") from None
    with engine:
        if not set(args.lang.split("+")).issubset(engine.GetLoadedLanguages()):
            raise ValueError("not all requested OCR languages were loaded")
        mode = tesserocr.PSM
        engine.SetPageSegMode({"page": mode.AUTO, "block": mode.SINGLE_BLOCK,
                                "line": mode.SINGLE_LINE, "sparse": mode.SPARSE_TEXT}[args.layout])
        for number, image in images(args.source, args.dpi, args.pages):
            engine.SetImage(image)
            engine.SetSourceResolution(args.dpi)
            text = engine.GetUTF8Text()
            emit(dict(page=number, text=text, confidence=engine.MeanTextConf()))
            engine.Clear()


def emit(data):
    print(json.dumps(data, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("inspect", "text", "tables", "layout", "render", "preview", "ocr",
                   "rotate", "assemble", "fill", "overlay"):
        cmd = commands.add_parser(action)
        if action == "assemble":
            cmd.add_argument("sources", type=Path, nargs="+")
            cmd.add_argument("--rotate", type=int, choices=(90, 180, 270))
        else:
            cmd.add_argument("source", type=Path)
        if action in ("assemble", "rotate"):
            cmd.add_argument("-o", "--output", type=Path, required=True)
        if action == "rotate":
            cmd.add_argument("--degrees", type=int, choices=(90, 180, 270), required=True,
                             help="clockwise turn in the full copy, preserving unselected pages")
        if action in ("fill", "overlay"):
            cmd.add_argument("values", type=Path)
            cmd.add_argument("output", type=Path)
            if action == "overlay":
                cmd.add_argument("--font", type=Path, action="append", help="TrueType font, repeat for fallbacks")
                cmd.add_argument("--fit", action="store_true", help="fit dense static boxes, checking placed text for overlap")
            else:
                cmd.add_argument("--font", type=Path, help="TrueType font for plain text and choice labels")
            cmd.add_argument("--proof", type=Path, metavar="DIR",
                             help="render changed pages in a new directory, all pages for final forms")
            cmd.add_argument("--dpi", type=int, help="proof resolution (default 144)")
        if action == "fill":
            cmd.add_argument("--flatten", action="store_true", help="explicit static print copy")
            cmd.add_argument("--final", action="store_true", help="also check existing values and appearances")
        if action in ("render", "preview"):
            cmd.add_argument("directory", type=Path)
            cmd.add_argument("--dpi", type=int, default=120)
        if action == "preview":
            cmd.add_argument("--boxes", type=Path, help="static overlay JSON; omit to mark actual form widgets")
            cmd.add_argument("--grid", action="store_true", help="include page rulers and a 10 pt grid")
        if action == "layout":
            cmd.add_argument("--guides", action="store_true", help="suggest outlined squares and ruled rows")
        if action == "ocr":
            cmd.add_argument("--lang", required=True)
            cmd.add_argument("--layout", choices=("page", "block", "line", "sparse"), default="page")
            cmd.add_argument("--tessdata", type=Path, help="directory of local traineddata files")
            cmd.add_argument("--dpi", type=int, default=250)
        if action not in ("fill", "overlay"):
            cmd.add_argument("--pages", help="1-based selection, e.g. 3,1-2; applied per input")
    args = parser.parse_args()
    if args.action in ("fill", "overlay"):
        if args.dpi is not None and not args.proof:
            parser.error("--dpi requires --proof for this command")
        if args.dpi is None:
            args.dpi = 144
    if args.action == "render":
        for number, image in output_images(args):
            image.save(args.directory / f"page-{number:04}.png")
    elif args.action == "ocr":
        ocr(args)
    elif args.action in ("tables", "layout"):
        import pdfplumber
        with pdfplumber.open(args.source) as pdf:
            for i in selection(args.pages, len(pdf.pages)):
                page = pdf.pages[i]
                if args.action == "tables":
                    emit(dict(page=i+1, tables=page.extract_tables()))
                else:
                    from placement import layout
                    emit(layout(page, suggest=args.guides))
                page.close()
    else:
        from pypdf.errors import PdfReadError
        try:
            document(args)
        except PdfReadError as exc:
            raise ValueError(str(exc)) from None


def document(args):
    if args.action == "rotate":
        rotate(args)
    elif args.action == "assemble":
        assemble(args)
    elif args.action == "fill":
        fill(args)
    elif args.action == "overlay":
        from pypdf import PdfWriter
        from typeset import overlay
        reader = read(args.source, editing=True)
        if has_form(reader):
            raise ValueError("use fill for interactive forms")
        writer = PdfWriter(clone_from=reader, keep_initial_header=True)
        items = read_plan(args.values)
        overlay(writer, items, args.font, fit=args.fit)
        proof_pages = sorted({item["page"]-1 for item in items}) if args.proof else None
        save(writer, args, len(reader.pages), proof_pages=proof_pages)
    elif args.action == "preview":
        preview(args)
    else:
        reader = read(args.source)
        if args.action == "inspect":
            info = dict(pages=len(reader.pages), xfa=xfa(reader))
            selected = None
            if args.pages:
                chosen = selection(args.pages, len(reader.pages))
                info["selected"] = [dict(page=i+1, rotation=reader.pages[i].rotation,
                                         cropbox=list(map(float, reader.pages[i].cropbox)))
                                    for i in chosen]
                selected = {i+1 for i in chosen}
            records = index(reader)
            if markers := signature_markers(reader, records.values()):
                info["signature_markers"] = markers
            info["fields"] = dict(fields(records, selected))
            emit(info)
        else:
            for i in selection(args.pages, len(reader.pages)):
                emit(dict(page=i+1, text=reader.pages[i].extract_text() or ""))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise SystemExit(str(exc)) from None
