"""Upload validators.

An uploaded spreadsheet is untrusted input. These checks run before the file is
stored or parsed, so a malformed or oversized file is rejected early.
"""

from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

# Leading bytes of the formats that are actually accepted. Checking content as
# well as the filename stops a renamed executable from being stored as ".xlsx".
_MAGIC_PREFIXES = {
    ".xlsx": [b"PK\x03\x04"],  # xlsx is a zip container
    ".xls": [b"\xd0\xcf\x11\xe0"],  # legacy OLE2 compound file
}


def validate_upload_size(uploaded_file):
    limit = settings.MAX_UPLOAD_SIZE_BYTES
    if uploaded_file.size > limit:
        raise ValidationError(
            f"File is too large. The maximum is {limit // (1024 * 1024)} MB."
        )


def validate_upload_extension(uploaded_file):
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        allowed = ", ".join(settings.ALLOWED_UPLOAD_EXTENSIONS)
        raise ValidationError(f"Unsupported file type. Allowed types: {allowed}.")
    return suffix


def validate_upload_contents(uploaded_file):
    """Checks the file's leading bytes match its extension."""
    suffix = Path(uploaded_file.name).suffix.lower()
    expected = _MAGIC_PREFIXES.get(suffix)
    if not expected:
        return  # CSV is plain text and has no signature to check.

    position = uploaded_file.tell()
    uploaded_file.seek(0)
    header = uploaded_file.read(8)
    uploaded_file.seek(position)

    if not any(header.startswith(prefix) for prefix in expected):
        raise ValidationError(
            f"The file contents do not look like a valid {suffix} spreadsheet."
        )


def validate_spreadsheet(uploaded_file):
    """Runs every upload check. Use as a model or form field validator."""
    validate_upload_size(uploaded_file)
    validate_upload_extension(uploaded_file)
    validate_upload_contents(uploaded_file)
