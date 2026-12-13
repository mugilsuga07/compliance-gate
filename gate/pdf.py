"""Turns PDF pages into images and reads their text layer when there is one."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

from gate.privacy import TIN_PATTERN, mask_tins


@dataclass(frozen=True)
class PdfContent:
    """What the AI is shown: one PNG per page plus any embedded text."""

    images: list[bytes]
    text: str

    @property
    def is_scan(self) -> bool:
        return not self.text.strip()


def read_pdf(path: Path, dpi: int = 150, mask_tax_ids: bool = False) -> PdfContent:
    """Render every page. With mask_tax_ids, full tax IDs are blacked out wherever there is a text layer."""
    images: list[bytes] = []
    texts: list[str] = []
    with pymupdf.open(path) as doc:
        for page in doc:
            text = page.get_text()
            if mask_tax_ids:
                for tin in set(TIN_PATTERN.findall(text)):
                    for rect in page.search_for(tin):
                        page.add_redact_annot(rect, text=mask_tins(tin), fontsize=10, fill=(0.9, 0.9, 0.9))
                page.apply_redactions()
                text = mask_tins(text)
            images.append(page.get_pixmap(dpi=dpi).tobytes("png"))
            texts.append(text)
    return PdfContent(images=images, text="\n".join(texts))
