"""Pure-Python MIME/magic-byte validation and TF-IDF content keyword extraction."""
import math
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from typing import Dict, List, Tuple


STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "you", "your", "all", "can", "will",
    "one", "two", "use", "using", "into", "more", "than", "then", "also",
    "been", "being", "their", "there", "these", "those", "which", "when",
    "where", "while", "what", "who", "how", "each", "other", "such", "only",
    "its", "it", "is", "in", "on", "at", "to", "of", "by", "as", "an", "or",
}


def validate_magic_bytes(ext: str, header_bytes: bytes) -> Tuple[bool, str]:
    """Validate file signature against its declared extension."""
    ext = ext.lower().lstrip(".")
    if not header_bytes:
        return True, "application/octet-stream"

    if ext == "pdf":
        if header_bytes.startswith(b"%PDF-"):
            return True, "application/pdf"
        return False, "application/pdf"

    if ext == "png":
        if header_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            return True, "image/png"
        return False, "image/png"

    if ext in ("jpg", "jpeg"):
        if header_bytes.startswith(b"\xff\xd8\xff"):
            return True, "image/jpeg"
        return False, "image/jpeg"

    if ext in ("zip", "docx", "xlsx", "pptx"):
        if header_bytes.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
            mime_map = {
                "zip": "application/zip",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            }
            return True, mime_map[ext]
        return False, "application/zip"

    if ext in ("doc", "xls", "ppt"):
        if header_bytes.startswith(b"\xd0\xcf\x11\xe0"):
            return True, "application/msword"
        return False, "application/msword"

    if ext in ("txt", "csv"):
        # Reject binary executables / null-byte payloads masquerading as text
        if b"\x00" in header_bytes[:1024]:
            return False, "text/plain"
        return True, "text/csv" if ext == "csv" else "text/plain"

    return False, "application/octet-stream"


def extract_text_from_file(path: str, ext: str, max_bytes: int = 200_000) -> str:
    """Safely extract searchable text from TXT, CSV, DOCX, and basic PDF streams."""
    ext = ext.lower().lstrip(".")
    try:
        if ext in ("txt", "csv"):
            with open(path, "rb") as fh:
                raw = fh.read(max_bytes)
            return raw.decode("utf-8", errors="ignore")

        if ext == "docx":
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" in zf.namelist():
                    xml_bytes = zf.read("word/document.xml")[:max_bytes]
                    root = ET.fromstring(xml_bytes)
                    texts = [elem.text for elem in root.iter() if elem.text]
                    return " ".join(texts)

        if ext == "pdf":
            with open(path, "rb") as fh:
                raw = fh.read(max_bytes)
            # Extract ASCII/printable parenthesized PDF text literals safely
            text_chunks = re.findall(rb"\(([^()]{2,120})\)", raw)
            decoded = " ".join(c.decode("latin-1", errors="ignore") for c in text_chunks[:500])
            return re.sub(r"[^a-zA-Z0-9\s_-]+", " ", decoded)
    except Exception:
        return ""
    return ""


def extract_tfidf_keywords(text: str, corpus_texts: List[str], top_k: int = 8) -> List[str]:
    """Compute classical TF-IDF top keywords from extracted text against corpus documents."""
    tokens = [
        t for t in re.split(r"[^a-zA-Z0-9]+", (text or "").lower())
        if len(t) >= 3 and not t.isdigit() and t not in STOP_WORDS
    ]
    if not tokens:
        return []

    tf = Counter(tokens)
    total_terms = len(tokens)
    num_docs = max(1, len(corpus_texts) + 1)

    df: Dict[str, int] = {}
    corpus_token_sets = []
    for doc in corpus_texts[:100]:
        doc_tokens = set(re.split(r"[^a-zA-Z0-9]+", (doc or "").lower()))
        corpus_token_sets.append(doc_tokens)

    scored = []
    for term, count in tf.items():
        if term not in df:
            df[term] = 1 + sum(1 for dset in corpus_token_sets if term in dset)
        tf_val = count / total_terms
        idf_val = math.log((1 + num_docs) / (1 + df[term])) + 1.0
        scored.append((tf_val * idf_val, term))

    scored.sort(key=lambda x: (-x[0], x[1]))
    return [term for _, term in scored[:top_k]]
