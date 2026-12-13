"""Content inspection for uploaded files (evidence, regulatory source documents). The browser's
declared type is never trusted: the file's bytes must match its extension, and formats that can
carry active content are checked.

Each check raises ValidationError with a user-facing reason. Limits are settings so the
institution can tune them (``EVIDENCE_MAX_BYTES``, ``EVIDENCE_MAX_UNZIPPED_BYTES``,
``EVIDENCE_MAX_ZIP_ENTRIES``)."""

import codecs
import re
import zipfile
from typing import IO, Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

_CHUNK = 64 * 1024
# PDF names that start scripts, launch programs or carry embedded files.
_PDF_ACTIVE = re.compile(rb"/(JavaScript|JS|Launch|EmbeddedFile|RichMedia|XFA)\b")
_OFFICE_PARTS = {".docx": "word/", ".xlsx": "xl/"}


def _mismatch() -> ValidationError:
    return ValidationError(_("The file content does not match its extension."))


def check_text(stream: IO[bytes]) -> None:
    """The whole file must be valid UTF-8 without NUL bytes."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    stream.seek(0)
    try:
        while chunk := stream.read(_CHUNK):
            if b"\x00" in chunk:
                raise _mismatch()
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError as exc:
        raise _mismatch() from exc
    finally:
        stream.seek(0)


def check_pdf(stream: IO[bytes]) -> None:
    stream.seek(0)
    tail = b""
    overlap = b""
    try:
        while chunk := stream.read(_CHUNK):
            window = overlap + chunk
            if _PDF_ACTIVE.search(window):
                raise ValidationError(
                    _("PDF files with scripts, launch actions or embedded files are not accepted.")
                )
            overlap = window[-32:]
            tail = (tail + chunk)[-2048:]
    finally:
        stream.seek(0)
    if b"%%EOF" not in tail:
        raise ValidationError(_("The PDF file is incomplete or damaged."))


def check_office(stream: IO[bytes], extension: str) -> None:
    """DOCX/XLSX are ZIP packages: verify the structure, refuse macros and decompression bombs."""
    max_unzipped: int = settings.EVIDENCE_MAX_UNZIPPED_BYTES
    max_entries: int = settings.EVIDENCE_MAX_ZIP_ENTRIES
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream) as package:
            entries = package.infolist()
            names = {e.filename for e in entries}
            if len(entries) > max_entries:
                raise ValidationError(_("The document has too many internal parts."))
            if "[Content_Types].xml" not in names or not any(
                n.startswith(_OFFICE_PARTS[extension]) for n in names
            ):
                raise _mismatch()
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise ValidationError(_("Documents with macros are not accepted."))
            total = 0
            for entry in entries:
                total += entry.file_size
                ratio = entry.file_size / max(entry.compress_size, 1)
                if total > max_unzipped or (entry.file_size > 1_000_000 and ratio > 200):
                    raise ValidationError(_("The document expands to an unsafe size."))
    except zipfile.BadZipFile as exc:
        raise _mismatch() from exc
    finally:
        stream.seek(0)


def check_png(head: bytes) -> None:
    if len(head) < 16 or head[12:16] != b"IHDR":
        raise _mismatch()


def check_jpeg(head: bytes) -> None:
    if len(head) < 4 or head[3] < 0xC0:
        raise _mismatch()


def inspect(stream: Any, extension: str, head: bytes) -> None:
    if extension in (".txt", ".csv"):
        check_text(stream)
    elif extension == ".pdf":
        check_pdf(stream)
    elif extension in _OFFICE_PARTS:
        check_office(stream, extension)
    elif extension == ".png":
        check_png(head)
    elif extension in (".jpg", ".jpeg"):
        check_jpeg(head)
