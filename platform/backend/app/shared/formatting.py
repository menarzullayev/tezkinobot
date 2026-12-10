"""Display and filename helpers: byte and duration formatting, filename sanitizing. Pure functions, no imports from the app."""

import re


def format_size(size_bytes: int) -> str:
    """Format bytes to human readable size."""
    size = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def format_duration(seconds: int) -> str:
    """Format seconds to human readable duration."""
    if not seconds:
        return ""
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m {secs}s"


def sanitize_filename(name: str) -> str:
    """Sanitize a filename against path-traversal / control-char injection and cap length."""
    if not name:
        return "unnamed_file"

    # Remove null bytes and path separators
    name = name.replace("\x00", "").replace("/", "_").replace("\\", "_")
    # Remove other dangerous characters
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)
    # Remove leading/trailing dots and spaces (Windows issues)
    name = name.strip(". ")

    if len(name) > 255:
        if "." in name:
            ext = name.rsplit(".", 1)[-1][:10]  # Max 10 char extension
            name = name[: 255 - len(ext) - 1] + "." + ext
        else:
            name = name[:255]

    return name if name else "unnamed_file"
