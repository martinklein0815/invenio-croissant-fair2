"""Infer Croissant record sets (column descriptions) from tabular files.

CSV/TSV: reads the first MAX_BYTES of the file, takes the first row as header and
infers a type per column from up to MAX_ROWS rows. Parquet: reads the schema
from the file footer (needs pyarrow; skipped when it is not installed).

Results are cached by file checksum, so each file is read once. The caller's
identity must be allowed to download the file, otherwise nothing is returned.
"""

import csv
import hashlib
import io
import logging
import re

from flask import current_app, g

log = logging.getLogger(__name__)

ALGO_VERSION = "1"
MAX_BYTES = 1024 * 1024
MAX_ROWS = 5000
MAX_FILES = 20
CACHE_TIMEOUT = 30 * 24 * 3600

CSV = "text/csv"
TSV = "text/tab-separated-values"
PARQUET = "application/x-parquet"

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")
_INT = re.compile(r"^[+-]?\d+$")
_BOOL = {"true", "false"}


def tabular_format(key, mimetype):
    """Return the Croissant encodingFormat for a tabular file, or None."""
    k = key.lower()
    m = (mimetype or "").lower()
    if k.endswith(".parquet") or m in ("application/x-parquet", "application/vnd.apache.parquet"):
        return PARQUET
    if k.endswith((".tsv", ".tab")) or m in (TSV, "text/tsv"):
        return TSV
    if k.endswith(".csv") or m == CSV:
        return CSV
    return None


def _is_float(v):
    try:
        float(v)
        return True
    except ValueError:
        return False


def infer_type(values):
    """Infer a schema.org/Croissant data type from string values."""
    vals = [v.strip() for v in values if v is not None and v.strip() != ""]
    if not vals:
        return "sc:Text"
    has_empty = len(vals) < len([v for v in values if v is not None])
    if all(v.lower() in _BOOL for v in vals):
        return "sc:Boolean"
    if all(_INT.match(v) for v in vals):
        # Missing values turn integer columns into floats in pandas-based loaders.
        return "sc:Float" if has_empty else "sc:Integer"
    if all(_is_float(v) for v in vals):
        return "sc:Float"
    if all(_DATE.match(v) for v in vals):
        return "sc:Date"
    if all(_DATETIME.match(v) for v in vals):
        return "sc:DateTime"
    return "sc:Text"


def _unique_names(header):
    seen, names = {}, []
    for i, h in enumerate(header):
        n = (h or "").strip() or f"column_{i + 1}"
        if n in seen:
            seen[n] += 1
            n = f"{n}_{seen[n]}"
        else:
            seen[n] = 1
        names.append(n)
    return names


def _fields(rs_id, file_id, columns):
    """Build cr:Field entries. columns = list of (column name in file, data type)."""
    out = []
    for name, dtype in columns:
        out.append({
            "@type": "cr:Field",
            "@id": f"{rs_id}/{name}",
            "name": name,
            "dataType": dtype,
            "source": {"fileObject": {"@id": file_id}, "extract": {"column": name}},
        })
    return out


def columns_from_text(data, fmt):
    """Return [(name, type)] for CSV/TSV bytes, or None if not usable."""
    if len(data) >= MAX_BYTES:
        # Drop the last, probably cut, line.
        data = data[: data.rfind(b"\n") + 1] or data
    text = data.decode("utf-8-sig", errors="replace")
    delimiter = "\t" if fmt == TSV else ","
    if fmt == CSV:
        # Loaders read CSV with commas only; skip files that use another delimiter.
        try:
            sniffed = csv.Sniffer().sniff(text[:65536], delimiters=",;\t|")
            if sniffed.delimiter != ",":
                return None
        except csv.Error:
            pass
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration:
        return None
    if len(header) < 1 or (len(header) == 1 and not header[0].strip()):
        return None
    names = _unique_names(header)
    if names != [h.strip() for h in header]:
        # Croissant extracts by the exact column name; renamed columns would not match.
        return None
    rows = []
    for i, row in enumerate(reader):
        if i >= MAX_ROWS:
            break
        rows.append(row)
    cols = []
    for idx, name in enumerate(names):
        cols.append((name, infer_type([r[idx] if idx < len(r) else "" for r in rows])))
    return cols


_ARROW_TYPES = {
    "bool": "sc:Boolean", "int8": "cr:Int8", "int16": "cr:Int16", "int32": "cr:Int32",
    "int64": "cr:Int64", "uint8": "cr:UInt8", "uint16": "cr:UInt16",
    "uint32": "cr:UInt32", "uint64": "cr:UInt64", "float": "cr:Float32",
    "halffloat": "cr:Float16", "double": "cr:Float64", "string": "sc:Text",
    "large_string": "sc:Text", "date32[day]": "sc:Date",
}


def columns_from_parquet(fileobj):
    try:
        import pyarrow.parquet as pq
    except ImportError:
        return None
    schema = pq.read_schema(fileobj)
    cols = []
    for f in schema:
        t = str(f.type)
        dtype = _ARROW_TYPES.get(t)
        if dtype is None and t.startswith("timestamp"):
            dtype = "sc:DateTime"
        cols.append((f.name, dtype or "sc:Text"))
    return cols


def _cache():
    try:
        from invenio_cache import current_cache
        return current_cache
    except Exception:
        return None


def _compute(record_id, key, fmt, identity):
    from invenio_rdm_records.proxies import current_rdm_records_service

    item = current_rdm_records_service.files.get_file_content(identity, record_id, key)
    stream = item.get_stream("rb")
    try:
        if fmt == PARQUET:
            return columns_from_parquet(stream)
        return columns_from_text(stream.read(MAX_BYTES), fmt)
    finally:
        stream.close()


def record_sets(obj, file_ids):
    """Return (record_sets, {file key: encodingFormat}) for a serialized record dict."""
    record_id = obj.get("id")
    entries = (obj.get("files") or {}).get("entries") or {}
    identity = getattr(g, "identity", None)
    if not record_id or not entries or identity is None or obj.get("is_draft"):
        return [], {}
    cache = _cache()
    sets, formats, used_ids, n = [], {}, set(file_ids.values()), 0
    for key, f in entries.items():
        fmt = tabular_format(key, f.get("mimetype"))
        if fmt is None:
            continue
        formats[key] = fmt
        n += 1
        if n > MAX_FILES:
            break
        checksum = f.get("checksum") or ""
        cache_key = "croissant:rs:{}:{}".format(
            ALGO_VERSION, hashlib.sha1(f"{checksum}|{key}|{fmt}".encode()).hexdigest()
        )
        try:
            cols = cache.get(cache_key) if (cache and checksum) else None
            if cols is None:
                # Raises if the identity may not download the file.
                cols = _compute(record_id, key, fmt, identity) or []
                if cache and checksum:
                    cache.set(cache_key, cols, timeout=CACHE_TIMEOUT)
            else:
                # Cached: still check that this identity may download the file.
                from invenio_rdm_records.proxies import current_rdm_records_service
                current_rdm_records_service.files.get_file_content(identity, record_id, key)
        except Exception as e:  # permission denied, missing file, parse error
            log.info("croissant: no record set for %s/%s: %s", record_id, key, e)
            continue
        if not cols:
            continue
        base = re.sub(r"[^A-Za-z0-9_.-]+", "_", key.rsplit(".", 1)[0]) or "records"
        rs_id, i = base, 1
        while rs_id in used_ids:
            i += 1
            rs_id = f"{base}_{i}"
        used_ids.add(rs_id)
        sets.append({
            "@type": "cr:RecordSet",
            "@id": rs_id,
            "name": rs_id,
            "description": f"Rows of {key}; column types inferred from the first rows.",
            "field": _fields(rs_id, file_ids[key], [tuple(c) for c in cols]),
        })
    return sets, formats
