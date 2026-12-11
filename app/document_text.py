"""Bounded plain-text extraction; files and document instructions are never executed."""
from io import BytesIO
from zipfile import ZipFile
import re
from defusedxml.ElementTree import fromstring
from fastapi import HTTPException
from pypdf import PdfReader

MAX_BYTES = 1024 * 1024

def extract(name, data):
    if not re.fullmatch(r"[\w ()-][\w .()-]{0,95}\.(pdf|docx|txt)", name, re.I) or not 0 < len(data) <= MAX_BYTES:
        raise HTTPException(422, "Invalid file name, format or size (maximum 1 MiB).")
    try:
        ext = name.rsplit(".", 1)[1].lower()
        if ext == "txt":
            sections = [data.decode("utf-8-sig")]
        elif ext == "pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted or len(reader.pages) > 64:
                raise ValueError
            sections = [page.extract_text() for page in reader.pages]
        else:
            with ZipFile(BytesIO(data)) as archive:
                if len(archive.infolist()) > 256 or sum(i.file_size for i in archive.infolist()) > 5_000_000:
                    raise ValueError
                root = fromstring(archive.read("word/document.xml"))
                ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                sections = [" ".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p")]
        if any("\x00" in s for s in sections) or sum(map(len, sections)) > 80_000:
            raise ValueError
        sections = [" ".join(s.split()) for s in sections]
        if not any(sections):
            raise ValueError
        return sections
    except Exception:
        raise HTTPException(422, "Unreadable, oversized or empty document.") from None

def chunks(sections):
    result = []
    for section, value in enumerate(sections, 1):
        while value:
            end = len(value) if len(value) <= 900 else value.rfind(" ", 600, 900)
            if end < 0:
                end = 900
            result.append((section, value[:end]))
            if len(result) > 128:
                raise HTTPException(422, "Document exceeds 128 chunks.")
            value = value[end:].lstrip()
    return result
