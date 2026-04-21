"""
Document Loader — PDF, DOCX, TXT Ingestion Pipeline

When a user uploads a document via the UI:
  1. File is saved to UPLOADS_DIR with a UUID prefix (sanitized filename)
  2. Text is extracted using the appropriate library:
       PDF  → PyMuPDF (fitz)
       DOCX → python-docx
       TXT  → plain read
  3. Text is split into overlapping chunks (512 chars, 64 char overlap)
  4. Each chunk is embedded (text → vector) and stored in ChromaDB
  5. When the user later asks a question, relevant chunks are retrieved via
     semantic search (RAG) and injected into the LLM context

This enables AURA to answer questions about uploaded documents.
"""

import uuid
from pathlib import Path
from server.config import UPLOADS_DIR, get_logger
from server.memory.semantic_memory import store_document_chunk

logger = get_logger(__name__)

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

CHUNK_SIZE = 512      # characters per chunk
CHUNK_OVERLAP = 64    # characters overlap between chunks


def _chunk_text(text: str) -> list[str]:
    """Split text into overlapping chunks."""
    chunks = []
    start = 0
    while start < len(text):
        end = start + CHUNK_SIZE
        chunks.append(text[start:end])
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return [c.strip() for c in chunks if c.strip()]


def _extract_text_from_pdf(file_path: Path) -> str:
    import fitz  # PyMuPDF
    logger.debug("Extracting text from PDF: %s", file_path.name)
    doc = fitz.open(str(file_path))
    text = "\n".join(page.get_text() for page in doc)
    logger.debug("PDF extracted: %d pages, %d chars", len(doc), len(text))
    return text


def _extract_text_from_docx(file_path: Path) -> str:
    from docx import Document
    logger.debug("Extracting text from DOCX: %s", file_path.name)
    doc = Document(str(file_path))
    text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    logger.debug("DOCX extracted: %d chars", len(text))
    return text


def _extract_text_from_txt(file_path: Path) -> str:
    logger.debug("Reading TXT file: %s", file_path.name)
    text = file_path.read_text(encoding="utf-8", errors="ignore")
    logger.debug("TXT read: %d chars", len(text))
    return text


def _extract_text(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return _extract_text_from_pdf(file_path)
    elif suffix in (".docx", ".doc"):
        return _extract_text_from_docx(file_path)
    elif suffix == ".txt":
        return _extract_text_from_txt(file_path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}")


async def ingest_document(file_bytes: bytes, filename: str) -> dict:
    """
    Save uploaded file, extract text, chunk it, embed each chunk,
    and store in ChromaDB. Returns metadata about the ingested doc.
    """
    doc_id = str(uuid.uuid4())
    # Sanitize filename to prevent path traversal attacks
    safe_filename = Path(filename).name.replace("..", "").strip()
    if not safe_filename:
        safe_filename = "unnamed_document"
    save_path = UPLOADS_DIR / f"{doc_id}_{safe_filename}"

    logger.info("Saving uploaded document: '%s' → %s", filename, save_path.name)
    save_path.write_bytes(file_bytes)

    text = _extract_text(save_path)
    chunks = _chunk_text(text)
    logger.info("Document '%s': %d chars → %d chunks", safe_filename, len(text), len(chunks))

    for i, chunk in enumerate(chunks):
        await store_document_chunk(chunk, doc_id=doc_id, doc_name=safe_filename, chunk_index=i)

    logger.info("Document ingestion complete: doc_id=%s, chunks=%d", doc_id, len(chunks))
    return {
        "doc_id": doc_id,
        "filename": safe_filename,
        "chunks": len(chunks),
        "characters": len(text),
    }
