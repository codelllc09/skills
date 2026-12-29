"""Join WordEval word_object results by case and actual DOCX digest. No paths or reference data in exports."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

METHOD = "word_object"
LABELS = {"passed": "通过", "failed": "未通过", "error": "运行错误", "missing": "未提交"}
TRACKS = {"atomic": 546, "compositional": 96}


def require(value, message):
    if not value:
        raise ValueError(message)


def summary(statuses):
    counts = Counter(statuses)
    require(set(counts) <= LABELS.keys(), "unknown status")
    total = sum(counts.values())
    return {**{k: counts[k] for k in LABELS}, "expected": total, "evaluated": total-counts["missing"]}


def compact(raw):
    """Run on the evaluation machine. Read only status, version and prediction identity."""
    provenance = raw["provenance"]
    release = provenance["release_integrity"]
    require(release["verified"] is True and release["release_id"] == "1.0.0", "unverified WordEval release")
    hashes = release["checked_artifacts"]
    require(set(hashes) == {"evaluation", "evaluate_wordeval.py", "wordeval"} and
            all(re.fullmatch("[0-9a-f]{64}", s) for s in hashes.values()), "invalid release fingerprints")
    version = provenance["environment"]["office"]["WINWORD.EXE"]["file_version"]
    require(re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", version), "missing desktop Word version")
    records = {}
    all_states = []
    for track, count in TRACKS.items():
        group = raw["tracks"][track]
        require(len(group["results"]) == count, "incomplete track")
        states = []
        for code, result in group["results"].items():
            require(re.fullmatch("case-"+track+"-[0-9a-f]{12}", code), "invalid case ID")
            state = result["methods"][METHOD]["status"]
            states.append(state)
            prediction = result["artifacts"]["prediction"]
            if state == "missing":
                require(prediction["state"] == "missing", "inconsistent missing answer")
                continue
            digest = prediction["sha256"]
            require(prediction["state"] == "present" and re.fullmatch("[a-f0-9]{64}", digest),
                    "missing prediction digest")
            records[code] = [state, digest]
        expected = group["methods"][METHOD]
        require(all(expected[k] == v for k, v in summary(states).items()), "track count mismatch")
        all_states.extend(states)
    expected = raw["methods"][METHOD]
    require(all(expected[k] == v for k, v in summary(all_states).items()), "total count mismatch")
    return {"method": METHOD, "release": release["release_id"], "fingerprints": hashes,
            "word": version, "results": records}


def combine(cases, digests, reports, fingerprints):
    states = {}
    version = None
    for report in reports:
        require(report["release"] == "1.0.0" and report["fingerprints"] == fingerprints
                and report["method"] == METHOD, "different release or method")
        require(version is None or version == report["word"], "different Word builds")
        version = report["word"]
        for code, (status, digest) in report["results"].items():
            require(code in cases and code not in states, "unknown or duplicate result "+code)
            require(status in ("passed", "failed", "error"), "invalid evaluated status")
            require(code in digests and digest == digests[code], "stale or unchecked prediction "+code)
            states[code] = status
    return {key: states.get(key, "missing") for key in cases}


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def validated(args):
    import wordeval
    from probes import plans
    rows = wordeval.cases(args.root)
    ids = {r["case_id"]: (r["track"], r["line"]) for r in rows}
    local, digests = {}, {}
    for line in (args.run/"checks.jsonl").read_text(encoding="utf-8").splitlines():
        check = json.loads(line)
        code = check["id"]
        key = (check["track"], check["line"])
        require(ids.get(code) == key and key not in local, "unexpected local case "+code)
        local[key] = check["status"]
        if check["status"] == "本地通过":
            path = args.run/key[0]/code/"pred.docx"
            digest = sha256(path.read_bytes()).hexdigest()
            require(digest == check["sha256"], "local answer changed "+code)
            digests[code] = digest
    recipes = plans()
    require(local.keys() == recipes.keys(), "local suite changed")
    fingerprints = read(args.root/"version.json")["fingerprints"]
    states = combine(ids, digests, map(read, args.reports), fingerprints)
    return rows, ids, recipes, local, digests, states


def history_matches(path, ids, digests, *, incremental=False):
    """Historical and interrupted logs may guide scheduling, never score a suite."""
    matches = {}
    seen = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        item = json.loads(line)
        code = item["id"]
        require(code in ids and code not in seen, "unknown or duplicate historical result "+code)
        seen.add(code)
        track, n = ids[code]
        require(item["key"] == track[0]+str(n) and type(item["official"]) is bool
                and item["s"] in ("passed", "failed", "error")
                and re.fullmatch("[a-f0-9]{64}", item["sha256"]), "invalid historical result "+code)
        if digests.get(code) == item["sha256"] and (item["official"] or incremental or item["s"] != "passed"):
            matches[code] = item["s"]
    return matches


def queue(ids, digests, states, history, first):
    labels = {f"{track[0].upper()}{n:03}": code for code, (track, n) in ids.items()}
    require(len(set(first)) == len(first) and set(first) <= labels.keys(), "invalid or repeated priority case")
    order = [labels[key] for key in first]
    order.extend(code for code, status in history.items() if status in ("failed", "error"))
    return [code for code in dict.fromkeys([*order, *ids])
            if code in digests and states[code] == "missing" and history.get(code) != "passed"]


def batch(run, out, ids, digests, states, limit, history=None, first=()):
    """Stage a bounded set of checked predictions. Never launch Word or modify the source run."""
    require(limit > 0, "choose a positive batch size")
    todo = queue(ids, digests, states, history or {}, first)
    require(todo, "no checked predictions remain")
    chosen = todo[:limit]
    copies = {}
    for code in chosen:
        path = Path(ids[code][0])/code/"pred.docx"
        data = (run/path).read_bytes()
        require(sha256(data).hexdigest() == digests[code], "changed during selection "+code)
        copies[path] = data
    out.mkdir()
    for path, data in copies.items():
        (out/path).parent.mkdir(parents=True)
        with (out/path).open("xb") as stream:
            stream.write(data)
    return len(chosen), len(todo)-len(chosen)


def verify(args):
    import wordeval
    rows, ids, recipes, local, digests, states = validated(args)
    if args.mode == "batch":
        matches = history_matches(args.history, ids, digests, incremental=args.incremental) if args.history else {}
        selected, remaining = batch(args.run, args.out, ids, digests, states, args.limit, matches, args.first)
        print("selected", selected, "remaining", remaining)
        return
    table = list(wordeval.inventory(rows, recipes, local))
    for row in table:
        code = row["题号"]
        row["Word判定"] = LABELS[states[code]]
        row["答卷SHA256"] = digests.get(code, "")
    with args.out.open("x", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=table[0])
        writer.writeheader()
        writer.writerows(table)
    for track in TRACKS:
        print(track, summary(states[k] for k, v in ids.items() if v[0] == track))
    print("total", summary(states.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    convert = sub.add_parser("compact")
    convert.add_argument("report", type=Path)
    convert.add_argument("out", type=Path)
    for mode in ("verify", "batch"):
        cmd = sub.add_parser(mode)
        for name in ("root", "run", "out"):
            cmd.add_argument(name, type=Path)
        cmd.add_argument("reports", nargs="+" if mode == "verify" else "*", type=Path)
        if mode == "batch":
            cmd.add_argument("--limit", type=int, required=True, help="maximum number of checked answers")
            cmd.add_argument("--history", type=Path, help="skip matching passes from complete historical batches")
            cmd.add_argument("--incremental", action="store_true", help="also skip matching partial passes for development")
            cmd.add_argument("--first", nargs="+", default=[], help="prioritize eligible items, e.g. A298 C080")
    args = parser.parse_args()
    if args.mode == "batch" and args.incremental and not args.history:
        parser.error("--incremental needs --history")
    if args.mode == "compact":
        data = compact(read(args.report))
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    else:
        verify(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(str(exc)) from None
