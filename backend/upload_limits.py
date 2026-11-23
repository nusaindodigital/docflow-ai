from typing import Any


async def read_upload_limited(upload: Any, max_bytes: int) -> tuple[bytes, int, bool]:
    """Read at most max_bytes + 1 bytes and report the best available file size."""
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")

    content = await upload.read(max_bytes + 1)
    reported_size = getattr(upload, "size", None)
    if isinstance(reported_size, int) and not isinstance(reported_size, bool) and reported_size >= 0:
        size = max(reported_size, len(content))
    else:
        size = len(content)

    return content, size, len(content) > max_bytes or size > max_bytes
