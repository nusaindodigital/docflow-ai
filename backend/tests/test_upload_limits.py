import pytest

from upload_limits import read_upload_limited


class FakeUpload:
    def __init__(self, content: bytes, size: int | None = None):
        self.content = content
        self.size = size
        self.requested_bytes = 0

    async def read(self, limit: int = -1) -> bytes:
        self.requested_bytes = limit
        return self.content[:limit]


@pytest.mark.asyncio
async def test_reads_only_up_to_limit_plus_one_byte():
    upload = FakeUpload(b"0123456789", size=10)

    content, size, too_large = await read_upload_limited(upload, max_bytes=4)

    assert content == b"01234"
    assert size == 10
    assert too_large is True
    assert upload.requested_bytes == 5


@pytest.mark.asyncio
async def test_accepts_file_at_exact_limit():
    upload = FakeUpload(b"1234", size=4)

    content, size, too_large = await read_upload_limited(upload, max_bytes=4)

    assert content == b"1234"
    assert size == 4
    assert too_large is False
    assert upload.requested_bytes == 5


@pytest.mark.asyncio
async def test_uses_read_length_when_upload_size_is_unavailable():
    upload = FakeUpload(b"12345")

    content, size, too_large = await read_upload_limited(upload, max_bytes=4)

    assert content == b"12345"
    assert size == 5
    assert too_large is True
    assert upload.requested_bytes == 5


@pytest.mark.asyncio
async def test_reports_empty_file_without_exceeding_limit():
    upload = FakeUpload(b"", size=0)

    content, size, too_large = await read_upload_limited(upload, max_bytes=4)

    assert content == b""
    assert size == 0
    assert too_large is False
    assert upload.requested_bytes == 5
