from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import get_settings
from app.core.config import Settings
from app.services.textbook_service import BOOK_ERRORS, TextbookLibrary

router = APIRouter(prefix="/api/v1/textbooks")


def library(settings: Settings = Depends(get_settings)) -> TextbookLibrary:
    return TextbookLibrary(settings.db_path.parent)


class BookBinding(BaseModel):
    file_path: str = Field(min_length=1, max_length=4096)
    title: str = Field(min_length=1, max_length=300)


class PdfExcerptRequest(BaseModel):
    page: int = Field(ge=1, le=100000, strict=True)


def checked_id(book_id: str):
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", book_id):
        raise HTTPException(400, "Invalid textbook ID.")


@router.get("/{book_id}")
def info(book_id: str, books: TextbookLibrary = Depends(library)):
    checked_id(book_id)
    try:
        return books.info(book_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except BOOK_ERRORS as exc:
        raise HTTPException(400, "Cannot read this textbook. Link a valid PDF or EPUB.") from exc


@router.put("/{book_id}/binding")
def bind(book_id: str, body: BookBinding, books: TextbookLibrary = Depends(library)):
    checked_id(book_id)
    try:
        return books.bind(book_id, Path(body.file_path), body.title)
    except (OSError, *BOOK_ERRORS) as exc:
        raise HTTPException(400, "Cannot link this file. Choose an existing PDF or EPUB textbook.") from exc


@router.get("/{book_id}/pdf")
def pdf(book_id: str, books: TextbookLibrary = Depends(library)):
    checked_id(book_id)
    try:
        path = books.path(book_id)
        if path.suffix.lower() != ".pdf":
            raise HTTPException(400, "This textbook is not a PDF.")
        return FileResponse(path, media_type="application/pdf", content_disposition_type="inline")
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/{book_id}/excerpt")
def excerpt(book_id: str, request: PdfExcerptRequest, books: TextbookLibrary = Depends(library)):
    checked_id(book_id)
    try:
        return books.pdf_excerpt(book_id, request.page)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except BOOK_ERRORS as exc:
        raise HTTPException(400, "Cannot create reading pages. Check the original PDF page and book edition.") from exc


@router.get("/{book_id}/chapter")
def chapter(book_id: str, href: str = Query(min_length=1, max_length=1000), books: TextbookLibrary = Depends(library)):
    checked_id(book_id)
    try:
        return books.chapter(book_id, href)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except BOOK_ERRORS as exc:
        raise HTTPException(400, "Cannot read this EPUB chapter.") from exc
