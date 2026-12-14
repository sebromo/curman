"""Reading user files (CSV, TXT, JSON, XLSX) into master-table rows.

Only the standard library and openpyxl (already used for exports). A file becomes a header list
and rows of text values; the column mapping then turns them into rows keyed by column code,
which `services.check_rows` validates exactly like rows typed in the screen. Nothing here writes
to the database.
"""

import csv
import datetime
import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from openpyxl import load_workbook

from .models import MasterTableColumn

MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 20_000
# An XLSX file is a zip archive; refuse ones that would expand far beyond the upload limit.
MAX_XLSX_UNCOMPRESSED = 60 * 1024 * 1024
FORMATS = ("csv", "txt", "json", "xlsx")
_DELIMITERS = ",;\t|"


@dataclass
class SourceTable:
    format: str
    headers: list[str]
    rows: list[dict[str, str]]


def _too_many_rows() -> ValidationError:
    return ValidationError(
        _("The file has more than %(max)s rows.") % {"max": f"{MAX_IMPORT_ROWS:,}"}
    )


def _text(value: Any) -> str:
    """A cell as text, without spreadsheet artefacts (3.0 → "3", dates → ISO)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime.datetime):
        return value.date().isoformat() if value.time() == datetime.time() else value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(Decimal(repr(value)))
    return str(value).strip()


def _unique_headers(raw: list[Any]) -> list[str]:
    headers: list[str] = []
    for index, value in enumerate(raw, start=1):
        name = _text(value) or _("Column %(n)s") % {"n": index}
        candidate, n = name, 2
        while candidate in headers:
            candidate, n = f"{name} ({n})", n + 1
        headers.append(candidate)
    return headers


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Spreadsheet programs on Windows often save CSV as Windows-1252.
        try:
            return content.decode("cp1252")
        except UnicodeDecodeError as exc:
            raise ValidationError(_("The file must be UTF-8 or Windows-1252 text.")) from exc


def _read_delimited(content: bytes, fmt: str) -> SourceTable:
    text = _decode(content)
    sample = "\n".join(text.splitlines()[:20])
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters=_DELIMITERS).delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        delimiter = max(_DELIMITERS, key=first.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    lines = [line for line in reader if any(cell.strip() for cell in line)]
    if not lines:
        raise ValidationError(_("The file is empty."))
    headers = _unique_headers(lines[0])
    if len(lines) - 1 > MAX_IMPORT_ROWS:
        raise _too_many_rows()
    rows = [
        {h: (line[i].strip() if i < len(line) else "") for i, h in enumerate(headers)}
        for line in lines[1:]
    ]
    return SourceTable(fmt, headers, rows)


def _read_json(content: bytes) -> SourceTable:
    try:
        data = json.loads(_decode(content))
    except json.JSONDecodeError as exc:
        raise ValidationError(_("The file is not valid JSON.")) from exc
    if isinstance(data, dict):
        data = data.get("rows", data.get("data"))
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValidationError(
            _('Use a JSON list of objects, or an object with a "rows" list of objects.')
        )
    if len(data) > MAX_IMPORT_ROWS:
        raise _too_many_rows()
    headers: list[str] = []
    for record in data:
        for key in record:
            if str(key) not in headers:
                headers.append(str(key))
    rows: list[dict[str, str]] = []
    for record in data:
        row: dict[str, str] = {}
        for key, value in record.items():
            if isinstance(value, dict | list):
                raise ValidationError(_("JSON values must be text, numbers, booleans or null."))
            row[str(key)] = _text(value)
        rows.append({h: row.get(h, "") for h in headers})
    return SourceTable("json", headers, rows)


def _read_xlsx(content: bytes) -> SourceTable:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_XLSX_UNCOMPRESSED:
                raise ValidationError(_("The file is too large."))
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise ValidationError(_("The file is not a valid XLSX workbook.")) from exc
    try:
        sheet = workbook.worksheets[0]
        values = (
            row
            for row in sheet.iter_rows(values_only=True)
            if any(v not in (None, "") for v in row)
        )
        header_row = next(values, None)
        if header_row is None:
            raise ValidationError(_("The file is empty."))
        headers = _unique_headers(list(header_row))
        rows: list[dict[str, str]] = []
        for line in values:
            if len(rows) >= MAX_IMPORT_ROWS:
                raise _too_many_rows()
            rows.append(
                {h: (_text(line[i]) if i < len(line) else "") for i, h in enumerate(headers)}
            )
    finally:
        workbook.close()
    return SourceTable("xlsx", headers, rows)


def read_file(filename: str, content: bytes) -> SourceTable:
    """Parse an uploaded file by its extension."""
    if len(content) > MAX_IMPORT_BYTES:
        raise ValidationError(
            _("The file is larger than %(max)s MB.") % {"max": MAX_IMPORT_BYTES // (1024 * 1024)}
        )
    fmt = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if fmt not in FORMATS:
        raise ValidationError(_("Use a CSV, TXT, JSON or XLSX file."))
    if fmt == "json":
        return _read_json(content)
    if fmt == "xlsx":
        return _read_xlsx(content)
    return _read_delimited(content, fmt)


def _normal(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.casefold()).strip("_")


def suggest_mapping(columns: list[MasterTableColumn], headers: list[str]) -> dict[str, str | None]:
    """Column code → file header with the same code or label (ignoring case and accents)."""
    by_name = {_normal(h): h for h in reversed(headers)}
    return {c.code: by_name.get(_normal(c.code)) or by_name.get(_normal(c.label)) for c in columns}


def clean_mapping(
    columns: list[MasterTableColumn], headers: list[str], mapping: dict[str, Any] | None
) -> dict[str, str | None]:
    """The user's mapping, checked; the suggestion when none is given."""
    if mapping is None:
        return suggest_mapping(columns, headers)
    codes = {c.code for c in columns}
    unknown = sorted(set(mapping) - codes)
    if unknown:
        raise ValidationError(
            {"mapping": _("Unknown columns: %(cols)s.") % {"cols": ", ".join(unknown)}}
        )
    result: dict[str, str | None] = {}
    for code in (c.code for c in columns):
        header = mapping.get(code) or None
        if header is not None and header not in headers:
            raise ValidationError(
                {"mapping": _("The file has no column %(name)s.") % {"name": header}}
            )
        result[code] = header
    return result


def map_rows(source: SourceTable, mapping: dict[str, str | None]) -> list[dict[str, Any]]:
    return [
        {code: (row.get(header, "") if header else "") for code, header in mapping.items()}
        for row in source.rows
    ]
