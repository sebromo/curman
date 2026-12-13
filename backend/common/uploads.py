"""Validation and private storage of uploaded files, shared by the modules that accept files.

Technical only: which module may store what, and who may read it, is decided by that module's
services. Files are stored outside any served directory under a random name and are reachable
only through an authorized API endpoint.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext as _

from . import content_checks

_ZIP = b"PK\x03\x04"
# extension -> (magic bytes or None for text, content type). Browser-supplied types are ignored.
ALLOWED_TYPES: dict[str, tuple[bytes | None, str]] = {
    ".pdf": (b"%PDF", "application/pdf"),
    ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
    ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    ".docx": (_ZIP, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xlsx": (_ZIP, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".txt": (None, "text/plain"),
    ".csv": (None, "text/csv"),
}


def private_storage() -> FileSystemStorage:
    """Private storage outside any served directory; files are only reachable through the API."""
    return FileSystemStorage(location=settings.PRIVATE_STORAGE_ROOT, base_url=None)


def safe_filename(name: str) -> str:
    base = os.path.basename(name.replace("\\", "/"))
    return re.sub(r"[^\w.\- ]", "_", base)[:200] or "file"


def validate_upload(
    upload: UploadedFile[Any], *, allowed: Collection[str] | None = None
) -> tuple[str, str]:
    """Returns (safe filename, detected content type) or raises ValidationError.

    ``allowed`` narrows the accepted extensions to a subset of ``ALLOWED_TYPES``."""
    filename = safe_filename(upload.name or "")
    extension = os.path.splitext(filename)[1].lower()
    if extension not in ALLOWED_TYPES or (allowed is not None and extension not in allowed):
        raise ValidationError(_("This file type is not allowed."))
    if upload.size is None or upload.size == 0 or upload.size > settings.EVIDENCE_MAX_BYTES:
        raise ValidationError(_("The file is empty or exceeds the size limit."))
    magic, content_type = ALLOWED_TYPES[extension]
    upload.seek(0)
    head = upload.read(8192)
    upload.seek(0)
    if magic is not None and not head.startswith(magic):
        raise ValidationError(_("The file content does not match its extension."))
    content_checks.inspect(upload, extension, head)
    return filename, content_type


@dataclass(frozen=True)
class StoredFile:
    path: str
    filename: str
    content_type: str
    size: int
    sha256: str


def store_private(
    upload: UploadedFile[Any], *, prefix: str, allowed: Collection[str] | None = None
) -> StoredFile:
    """Validates ``upload``, computes its SHA-256 and saves it under a random private name."""
    filename, content_type = validate_upload(upload, allowed=allowed)
    digest = hashlib.sha256()
    for chunk in upload.chunks():
        digest.update(chunk)
    upload.seek(0)
    token = uuid.uuid4().hex
    path = private_storage().save(f"{prefix}/{token[:2]}/{token}", upload)
    return StoredFile(
        path=path,
        filename=filename,
        content_type=content_type,
        size=upload.size or 0,
        sha256=digest.hexdigest(),
    )


def stored_sha256(path: str) -> str:
    """Recomputes the checksum of a stored file (integrity check before relying on it)."""
    digest = hashlib.sha256()
    with private_storage().open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
