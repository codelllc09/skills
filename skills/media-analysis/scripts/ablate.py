#!/usr/bin/env python3
"""Ablation helpers: zero selected feature columns/rows of an array, and compare file SHA-256."""
import argparse
import hashlib
import os
import sys

if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            try:
                _stream.reconfigure(encoding="utf-8")
            except Exception:
                pass


def fail(msg, code=1):
    sys.stderr.write(msg.rstrip() + "\n")
    raise SystemExit(code)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_int_list(text):
    out = []
    for p in text.split(","):
        p = p.strip()
        if not p:
            continue
        try:
            out.append(int(p))
        except ValueError:
            raise SystemExit("error: --cols must be comma-separated integer indices")
    if not out:
        raise SystemExit("error: --cols is empty")
    return out


def parse_rows(text):
    if ":" not in text:
        raise SystemExit("error: --rows must be A:B (start:stop, stop exclusive)")
    a, _, b = text.partition(":")
    try:
        a = int(a) if a.strip() else 0
        b = int(b) if b.strip() else None
    except ValueError:
        raise SystemExit("error: --rows must be A:B (start:stop, stop exclusive)")
    if b is not None and b <= a:
        raise SystemExit("error: --rows needs stop > start")
    return a, b


def load_array(path):
    try:
        import numpy as np
    except Exception as exc:
        fail(f"error: ablate.py needs numpy ({exc})")
    if not os.path.isfile(path):
        fail(f"error: file not found: {path}")
    if path.lower().endswith(".npz"):
        z = np.load(path, allow_pickle=False)
        keys = list(z.keys())
        if not keys:
            fail("error: .npz has no arrays")
        return z[keys[0]]
    try:
        arr = np.load(path, allow_pickle=False)
    except Exception as exc:
        fail(f"error: cannot load {path} as .npy/.npz ({exc})")
    return arr


def cmd_zero(args):
    try:
        import numpy as np
    except Exception as exc:
        fail(f"error: ablate.py needs numpy ({exc})")
    arr = load_array(args.input)
    if arr.ndim not in (1, 2):
        fail("error: only 1-D or 2-D arrays can be zeroed")
    out = arr.copy()
    r0, r1 = (0, out.shape[0]) if out.ndim == 1 else ((parse_rows(args.rows) if args.rows else (0, out.shape[0])))
    if out.ndim == 1:
        if args.rows:
            fail("error: --rows only applies to 2-D arrays")
        cols = parse_int_list(args.cols)
        for c in cols:
            if not (0 <= c < out.shape[0]):
                fail(f"error: column index {c} out of range for 1-D array of length {out.shape[0]}")
        out[cols] = args.value
        nzero = len(cols)
    else:
        cols = parse_int_list(args.cols)
        for c in cols:
            if not (0 <= c < out.shape[1]):
                fail(f"error: column index {c} out of range for array with {out.shape[1]} columns")
        if r1 is None:
            r1 = out.shape[0]
        if r0 < 0 or r1 > out.shape[0]:
            fail(f"error: rows {r0}:{r1} out of range for array with {out.shape[0]} rows")
        out[r0:r1, cols] = args.value
        nzero = (r1 - r0) * len(cols)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    with open(args.out, "wb") as fh:
        if args.out.lower().endswith(".npz"):
            np.savez_compressed(fh, arr=out)
        else:
            np.save(fh, out)
    print(f"in_sha256={sha256_file(args.input)}")
    print(f"out_sha256={sha256_file(args.out)}")
    print(f"zeroed={nzero} shape={list(out.shape)} out={os.path.abspath(args.out)}")
    return 0


def cmd_compare(args):
    for p in (args.a, args.b):
        if not os.path.isfile(p):
            fail(f"error: file not found: {p}")
    ha, hb = sha256_file(args.a), sha256_file(args.b)
    print(f"a_sha256={ha}")
    print(f"b_sha256={hb}")
    print(f"identical {ha == hb}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Ablation helpers: zero array columns/rows, compare SHA-256.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    z = sub.add_parser("zero", help="write a copy of an array with selected columns/rows set to a value")
    z.add_argument("input", help="input .npy/.npz")
    z.add_argument("out", help="output .npy/.npz")
    z.add_argument("--cols", required=True, help="comma-separated column indices (or indices for 1-D)")
    z.add_argument("--rows", help="row slice A:B for 2-D arrays (default all rows)")
    z.add_argument("--value", type=float, default=0.0, help="fill value (default 0)")
    z.set_defaults(func=cmd_zero)

    c = sub.add_parser("compare", help="print SHA-256 of two files and whether they are identical")
    c.add_argument("a")
    c.add_argument("b")
    c.set_defaults(func=cmd_compare)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(1)
