import os
from typing import Optional, Protocol


class OcrAdapter(Protocol):
    name: str

    async def extract_pages(self, data: bytes, file_type: str) -> list[str]: ...


# Provider adapters (Azure, Google, AWS) register here once one is approved and configured.
PROVIDERS: dict[str, type] = {}


def configured_adapter() -> Optional[OcrAdapter]:
    provider = os.environ.get("OCR_PROVIDER", "").strip().lower()
    return PROVIDERS[provider]() if provider in PROVIDERS else None


OCR_NOT_CONFIGURED = "ocr_not_configured"
OCR_ACTION = "Upload a text-based PDF of this document. OCR stays off until a provider is approved and configured."
