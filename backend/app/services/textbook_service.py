from __future__ import annotations

import base64
from html import escape
import json
import mimetypes
from pathlib import Path
import posixpath
import threading
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
import zipfile

from pypdf import PdfReader
from pypdf.errors import PdfReadError

BOOK_ERRORS = (ValueError, KeyError, StopIteration, ET.ParseError, zipfile.BadZipFile, PdfReadError)

_lock = threading.RLock()
_MAX_ENTRY = 32 * 1024 * 1024
_HTML_TAGS = {"p", "div", "span", "h1", "h2", "h3", "h4", "h5", "h6", "strong", "em", "b", "i", "u", "sub", "sup", "br", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "caption", "blockquote", "pre", "code", "hr"}


class TextbookLibrary:
    """Machine-local book bindings. Paths never enter the graph or model context."""
    def __init__(self, directory: Path):
        self.file = directory / "textbook-bindings.json"

    def bindings(self) -> dict:
        if not self.file.exists():
            return {}
        return json.loads(self.file.read_text(encoding="utf-8"))

    def bind(self, book_id: str, path: Path, title: str) -> dict:
        path = path.resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".epub"}:
            raise ValueError("Choose a PDF or EPUB textbook.")
        if path.suffix.lower() == ".pdf":
            with path.open("rb") as stream:
                if stream.read(5) != b"%PDF-":
                    raise ValueError("This file is not a PDF.")
            len(PdfReader(path).pages)
        else:
            self.epub_info(path)
        with _lock:
            books = self.bindings()
            books[book_id] = {"path": str(path), "title": title}
            self.file.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.file.with_suffix(".tmp")
            temporary.write_text(json.dumps(books, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.file)
        return self.info(book_id)

    def path(self, book_id: str) -> Path:
        binding = self.bindings().get(book_id)
        if not binding:
            raise FileNotFoundError("Textbook is not linked on this computer. Choose the book file.")
        path = Path(binding["path"])
        if not path.is_file():
            raise FileNotFoundError("Textbook file moved or is missing. Link it again.")
        return path

    def info(self, book_id: str) -> dict:
        path = self.path(book_id)
        info = {"book_id": book_id, "title": self.bindings()[book_id]["title"], "format": path.suffix.lower()[1:]}
        if path.suffix.lower() == ".pdf":
            return {**info, "page_count": len(PdfReader(path).pages), "file_size": path.stat().st_size}
        return {**info, "chapters": self.epub_info(path)}

    @staticmethod
    def read_entry(archive: zipfile.ZipFile, name: str) -> bytes:
        entry = archive.getinfo(name)
        if entry.file_size > _MAX_ENTRY:
            raise ValueError("Textbook chapter or image is too large.")
        return archive.read(entry)

    @classmethod
    def epub_info(cls, path: Path) -> list[dict]:
        with zipfile.ZipFile(path) as archive:
            container = ET.fromstring(cls.read_entry(archive, "META-INF/container.xml"))
            rootfile = next(node.attrib["full-path"] for node in container.iter() if node.tag.endswith("rootfile"))
            package = ET.fromstring(cls.read_entry(archive, rootfile))
            folder = posixpath.dirname(rootfile)
            manifest = {node.attrib["id"]: node for node in package.iter() if node.tag.endswith("}item")}
            chapters = []
            for node in package.iter():
                if not node.tag.endswith("itemref"):
                    continue
                item = manifest[node.attrib["idref"]]
                if item.attrib.get("media-type") != "application/xhtml+xml":
                    continue
                name = posixpath.normpath(posixpath.join(folder, unquote(item.attrib["href"])))
                document = ET.fromstring(cls.read_entry(archive, name))
                title = next(("".join(element.itertext()).strip() for element in document.iter()
                              if element.tag.rsplit("}", 1)[-1] in {"h1", "title"} and "".join(element.itertext()).strip()), name)
                chapters.append({"href": name, "title": title})
            return chapters

    def chapter(self, book_id: str, href: str) -> dict:
        path = self.path(book_id)
        if path.suffix.lower() != ".epub":
            raise ValueError("This textbook is not an EPUB.")
        location = urlsplit(href)
        if location.scheme or location.netloc or location.query:
            raise ValueError("Invalid EPUB chapter.")
        name = unquote(location.path)
        chapters = self.epub_info(path)
        if name not in {chapter["href"] for chapter in chapters}:
            raise ValueError("Chapter is not in this textbook's reading order.")
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(self.read_entry(archive, name))
            body = next((node for node in root.iter() if node.tag.rsplit("}", 1)[-1] == "body"), root)
            image_bytes = 0

            def render(node):
                nonlocal image_bytes
                tag = node.tag.rsplit("}", 1)[-1].lower()
                if tag in {"script", "style", "iframe", "object", "embed", "form"}:
                    return ""
                if tag == "img":
                    source = urlsplit(node.attrib.get("src", ""))
                    if source.scheme or source.netloc:
                        return ""
                    image_name = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(source.path)))
                    mime = mimetypes.guess_type(image_name)[0]
                    if mime not in {"image/png", "image/jpeg", "image/gif", "image/webp"}:
                        return escape(node.attrib.get("alt", ""))
                    data = self.read_entry(archive, image_name)
                    image_bytes += len(data)
                    if image_bytes > 24 * 1024 * 1024:
                        raise ValueError("Chapter images are too large.")
                    return f'<img alt="{escape(node.attrib.get("alt", ""), quote=True)}" src="data:{mime};base64,{base64.b64encode(data).decode()}"/>'
                content = escape(node.text or "") + "".join(render(child) + escape(child.tail or "") for child in node)
                if tag not in _HTML_TAGS:
                    tag = "div" if tag in {"body", "section", "article"} else "span"
                attributes = ""
                if node.attrib.get("id"):
                    attributes += f' id="{escape(node.attrib["id"], quote=True)}"'
                for key in ("colspan", "rowspan"):
                    if node.attrib.get(key, "").isdigit():
                        attributes += f' {key}="{node.attrib[key]}"'
                return f"<{tag}{attributes}>{content}</{tag}>"

            return {"href": name, "anchor": unquote(location.fragment), "html": render(body)}
