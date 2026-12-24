"""Document extraction, text cleaning, and SHA-256 deduplication hashing."""

import hashlib
import re
from pathlib import Path

from pypdf import PdfReader


def compute_content_hash(text: str) -> str:
    """SHA-256 digest used to skip duplicate document ingestion & embedding costs."""
    normalised = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def clean_text(raw: str) -> str:
    """Remove null bytes, collapse erratic whitespace, and normalise line breaks."""
    text = raw.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text_from_file(file_path: Path) -> str:
    """Extract plain text from .pdf, .md, or .txt documents."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return clean_text("\n\n".join(pages))
    if suffix in {".txt", ".md", ".csv", ".log"}:
        return clean_text(file_path.read_text(encoding="utf-8", errors="ignore"))
    raise ValueError(f"Unsupported file format '{suffix}'. Supported: .pdf, .md, .txt")
