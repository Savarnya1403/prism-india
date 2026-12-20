#!/usr/bin/env python3
"""Make every Parquet partition of a warehouse table share one schema.
Backfilled partitions can hold columns that are empty in older source files (e.g. 'trades' before NSE published it);
pyarrow then stores them as type null, and multi-file readers fail. The reference schema is the newest partition's;
null-typed columns are cast to it and missing columns added as nulls. Values are never changed.
Usage: normalize.py [table ...]   (default: every table)"""
import os, sys
import pyarrow as pa, pyarrow.parquet as pq
WH = os.path.join(os.path.dirname(__file__), "..", "..", "warehouse")


def fix(table):
    d = os.path.join(WH, table)
    files = sorted(f for f in os.listdir(d) if f.endswith(".parquet"))
    if len(files) < 2:
        return 0
    # reference: union of the most-specific type seen for each column (newest file first)
    ref = {}
    for f in reversed(files):
        for fld in pq.read_schema(os.path.join(d, f)):
            if fld.name not in ref or pa.types.is_null(ref[fld.name]):
                ref[fld.name] = fld.type
    order = [x.name for x in pq.read_schema(os.path.join(d, files[-1]))] + [k for k in ref if k not in [x.name for x in pq.read_schema(os.path.join(d, files[-1]))]]
    n = 0
    for f in files:
        p = os.path.join(d, f)
        s = pq.read_schema(p)
        if [x.name for x in s] == order and all(s.field(c).type == ref[c] for c in order):
            continue
        t = pq.read_table(p)
        cols = []
        for c in order:
            if c in t.column_names:
                col = t[c]
                cols.append(col.cast(ref[c]) if col.type != ref[c] else col)
            else:
                cols.append(pa.nulls(len(t), ref[c]))
        pq.write_table(pa.table(cols, names=order), p + ".tmp", compression="zstd")
        os.replace(p + ".tmp", p)
        n += 1
    return n


if __name__ == "__main__":
    for t in sys.argv[1:] or sorted(os.listdir(WH)):
        if os.path.isdir(os.path.join(WH, t)):
            try:
                k = fix(t)
                if k:
                    print("normalized", t, k, "files", flush=True)
            except Exception as e:
                print("normalize failed", t, repr(e)[:120], flush=True)
