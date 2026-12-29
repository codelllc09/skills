"""Move selected bibliographic metadata between CSL JSON and a document-local Word source list."""
from datetime import date
import json
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from lxml import etree as ET

from package_io import REL, RID, relpath

B = "{http://schemas.openxmlformats.org/officeDocument/2006/bibliography}"
DS = "{http://schemas.openxmlformats.org/officeDocument/2006/customXml}"
TAG = re.compile(r"[\w.:-]{1,255}")
KINDS = {"article-journal": ("JournalArticle", "JournalName"), "book": ("Book", None),
         "chapter": ("BookSection", "BookTitle"), "paper-conference": ("ConferenceProceedings", "ConferenceName"),
         "report": ("Report", None), "webpage": ("DocumentFromInternetSite", "InternetSiteTitle")}
ATTRS = {"title": "Title", "title-short": "ShortTitle", "volume": "Volume", "issue": "Issue", "page": "Pages",
         "publisher": "Publisher", "publisher-place": "City", "edition": "Edition", "URL": "URL"}
DOI = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)", re.I)


def citation(code, *, strict=True):
    """Read the primary and all secondary sources, including Word's quoted field arguments."""
    tokens = re.findall(r'"[^"]*"|\S+', code)
    if len(tokens) < 2 or tokens[0].upper() != "CITATION":
        raise ValueError("expected a citation tag")
    args = [s.strip('"') for s in tokens[1:]]
    tags, page = [args[0]], None
    i = 1
    while i < len(args):
        flag = args[i].lower()
        i += 1
        if flag not in (r"\m", r"\p", r"\l"):
            if strict:
                raise ValueError("unsupported citation switch; preserve the live field")
            continue
        if i == len(args):
            raise ValueError("incomplete citation field")
        arg = args[i]
        i += 1
        if flag == r"\m":
            tags.append(arg)
        elif flag == r"\p":
            if strict and (page is not None or not re.fullmatch(r"\d{1,6}(?:[-–]\d{1,6})?", arg)):
                raise ValueError("unsupported citation page locator")
            page = arg
        elif not arg.isdecimal():
            raise ValueError("invalid citation locale")
    if any(not TAG.fullmatch(k) for k in tags) or len(set(tags)) != len(tags):
        raise ValueError("invalid or duplicate citation tag")
    if strict and page is not None and len(tags) > 1:
        raise ValueError("ambiguous page in grouped citation")
    return tags, page


def guid():
    return "{"+str(uuid4()).upper()+"}"


def new_list(parts):
    used = {p.casefold() for p in parts.package.namelist()}
    for i in range(1, len(used)+2):
        path, prop = f"customXml/item{i}.xml", f"customXml/itemProps{i}.xml"
        if not any(p.casefold() in used for p in (path, prop, relpath(path))):
            break
    root = ET.Element(B+"Sources", nsmap={"b": B[1:-1]}, SelectedStyle=r"\IEEE2006OfficeOnline.xsl", StyleName="IEEE")
    item = ET.Element(DS+"datastoreItem", {DS+"itemID": guid()}, nsmap={"ds": DS[1:-1]})
    ET.SubElement(ET.SubElement(item, DS+"schemaRefs"), DS+"schemaRef", {DS+"uri": B[1:-1]})
    rels = ET.Element(REL+"Relationships", nsmap={None: REL[1:-1]})
    ET.SubElement(rels, REL+"Relationship", Id="rId1", Type=RID[1:-1]+"/customXmlProps", Target=prop.split("/")[-1])
    parts.create(path, "application/xml", root)
    parts.create(prop, "application/vnd.openxmlformats-officedocument.customXmlProperties+xml", item)
    parts.changes[relpath(path)] = rels
    parts.link("customXml", path)
    return path, root


def value(obj, key):
    v = obj.get(key, "")
    if type(v) not in (str, int) or any(c in str(v) for c in "\n\r\t"):
        raise ValueError("expected single-line metadata for "+key)
    return str(v).strip()


def child(parent, field, data):
    if data:
        ET.SubElement(parent, B+field).text = data


def write_names(parent, people, role):
    if not isinstance(people, list) or not people or not all(isinstance(p, dict) for p in people):
        raise ValueError("expected a non-empty author or editor list")
    group = ET.SubElement(parent, B+role)
    if len(people) == 1 and role == "Author" and set(people[0]) == {"literal"} and value(people[0], "literal"):
        child(group, "Corporate", value(people[0], "literal"))
        return
    names = ET.SubElement(group, B+"NameList")
    for person in people:
        if set(person)-{"family", "given"} or not value(person, "family"):
            raise ValueError("use family/given names or a single corporate author")
        el = ET.SubElement(names, B+"Person")
        child(el, "Last", value(person, "family"))
        child(el, "First", value(person, "given"))


def source_doi(node):
    for attr in ("DOI", "StandardNumber", "URL", "Comments"):
        match = DOI.fullmatch(node.findtext(B+attr, "").strip())
        if match:
            return match[1]
    return ""


def append_sources(root, records, path):
    data = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".bib":
        with TemporaryDirectory() as tmp:
            result = subprocess.run(["pandoc", "--sandbox", "--fail-if-warnings", "--data-dir="+tmp,
                                     "-f", "bibtex", "-t", "csljson"], input=data, encoding="utf-8",
                                    cwd=tmp, capture_output=True, timeout=30)
        if result.returncode or result.stderr.strip():
            raise ValueError("BibTeX conversion failed: "+result.stderr.strip()[:240])
        data = result.stdout
    rows = json.loads(data)
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected a non-empty CSL JSON array")
    tags = {t.casefold() for t in records}
    dois = {source_doi(n).casefold() for n in records.values()}
    ignored = set()
    for row in rows:
        tag, kind = value(row, "id"), value(row, "type")
        if not TAG.fullmatch(tag) or tag.casefold() in tags:
            raise ValueError("invalid or duplicate source tag: "+tag)
        tags.add(tag.casefold())
        if kind not in KINDS or not value(row, "title"):
            raise ValueError(tag+": expected a title and a supported CSL source type")
        item = ET.SubElement(root, B+"Source")
        source, container = KINDS[kind]
        child(item, "Tag", tag)
        child(item, "SourceType", source)
        child(item, "Guid", guid())
        if "author" in row or "editor" in row:
            authors = ET.SubElement(item, B+"Author")
            for role in ("author", "editor"):
                if role in row:
                    write_names(authors, row[role], role.title())
        for key, name in ATTRS.items():
            child(item, name, value(row, key))
        if container:
            child(item, container, value(row, "container-title"))
        if "issued" in row:
            issued = row["issued"]
            parts = issued.get("date-parts") if isinstance(issued, dict) else None
            if (not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], list)
                    or not 1 <= len(parts[0]) <= 3 or not all(type(n) is int and 1 <= n <= 9999 for n in parts[0])):
                raise ValueError(tag+": expected one issued.date-parts date")
            date(*(parts[0]+[1]*(3-len(parts[0]))))
            for k, n in zip(("Year", "Month", "Day"), parts[0]):
                child(item, k, str(n))
        if value(row, "DOI"):
            match = DOI.fullmatch(value(row, "DOI"))
            if not match:
                raise ValueError(tag+": invalid DOI")
            doi = match[1]
            if value(row, "URL"):
                if source_doi(item) and source_doi(item).casefold() != doi.casefold():
                    raise ValueError(tag+": DOI and URL disagree")
                child(item, "Comments", "DOI: "+doi)
            else:
                child(item, "URL", "https://doi.org/"+doi)
        doi = source_doi(item).casefold()
        if doi and doi in dois:
            raise ValueError(tag+": duplicate DOI")
        dois.add(doi)
        ignored.update(set(row)-ATTRS.keys()-{"id", "author", "editor", "type", "issued", "DOI"}
                       -({"container-title"} if container else set()))
    return dict(imported=len(rows), total=len(tags), unmapped=sorted(ignored))


def to_csl(tag, item):
    kind = next((k for k, (v, _) in KINDS.items() if v == item.findtext(B+"SourceType")), None)
    if not kind or not item.findtext(B+"Title", "").strip():
        raise ValueError(tag+": unsupported or incomplete source")
    row = {"id": tag, "type": kind}
    for key, name in {**ATTRS, "container-title": KINDS[kind][1]}.items():
        if name and (data := item.findtext(B+name)):
            row[key] = data
    if doi := source_doi(item):
        row["DOI"] = doi
    if year := item.findtext(B+"Year"):
        parts = [year, item.findtext(B+"Month"), item.findtext(B+"Day")]
        used = [v for v in parts if v]
        if parts[:len(used)] != used or not all(v.isdecimal() for v in used):
            raise ValueError(tag+": verify source dates before formatting")
        row["issued"] = {"date-parts": [list(map(int, used))]}
    for role in ("Author", "Editor"):
        node = item.find(B+"Author/"+B+role)
        if node is None:
            continue
        people = []
        if company := node.findtext(B+"Corporate"):
            people.append({"literal": company})
        for person in node.findall(B+"NameList/"+B+"Person"):
            family = " ".join(n.text or "" for n in person.findall(B+"Last"))
            given = " ".join(n.text or "" for k in ("First", "Middle") for n in person.findall(B+k))
            if not family.strip():
                raise ValueError(tag+": incomplete personal name")
            people.append({"family": family, "given": given})
        if not people:
            raise ValueError(tag+": incomplete source names")
        row[role.lower()] = people
    return row
