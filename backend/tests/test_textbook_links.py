from pathlib import Path
import tempfile
import unittest
import zipfile

from pypdf import PdfWriter

from agent_test_support import install_client
from app.models.domain import QuizQuestion, StudyReference
from app.services.quiz_service import QuizService
from app.services.textbook_service import TextbookLibrary


def pdf(path):
    writer = PdfWriter()
    for _ in range(3): writer.add_blank_page(width=500, height=700)
    with path.open("wb") as stream: writer.write(stream)


def epub(path):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        archive.writestr("OEBPS/content.opf", '<package xmlns="http://www.idpf.org/2007/opf"><manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="chapter"/></spine></package>')
        archive.writestr("OEBPS/chapter.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t tests</title></head><body><h1 id="paired">Paired t test</h1><p>Use differences <sup>2</sup>.</p><script>alert(1)</script><a href="javascript:alert(2)">Read</a><img src="https://example.org/track.png" onerror="alert(3)"/></body></html>')


class TextbookApiTests(unittest.TestCase):
    def setUp(self):
        self.client, self.repo, self.runtime = install_client(self)
        self.root = self.runtime.settings.db_path.parent
        self.pdf = self.root / "医学教材.pdf"
        pdf(self.pdf)

    def test_bound_pdf_metadata_and_range_are_authenticated_and_paths_are_not_returned(self):
        self.assertEqual(self.client.get("/api/v1/textbooks/medical").status_code, 404)
        response = self.client.put("/api/v1/textbooks/medical/binding", json={"file_path": str(self.pdf), "title": "医学统计学"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["page_count"], 3)
        self.assertNotIn("path", response.json())
        response = self.client.get("/api/v1/textbooks/medical/pdf", headers={"Range": "bytes=0-19"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(len(response.content), 20)
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertTrue(response.headers["Content-Range"].startswith("bytes 0-19/"))
        self.runtime.auth.store.delete()
        self.assertEqual(self.client.get("/api/v1/textbooks/medical/pdf").status_code, 401)

    def test_invalid_files_cannot_be_bound_and_missing_files_can_be_relinked(self):
        invalid = self.root / "fake.pdf"
        invalid.write_text("Not a PDF")
        response = self.client.put("/api/v1/textbooks/medical/binding", json={"file_path": str(invalid), "title": "Book"})
        self.assertEqual(response.status_code, 400)
        library = TextbookLibrary(self.root)
        library.bind("medical", self.pdf, "Book")
        self.pdf.rename(self.root / "moved.pdf")
        self.assertEqual(self.client.get("/api/v1/textbooks/medical").status_code, 404)
        library.bind("medical", self.root / "moved.pdf", "Book")
        self.assertEqual(self.client.get("/api/v1/textbooks/medical").status_code, 200)

    def test_reading_copy_starts_at_the_requested_original_page_and_preserves_source(self):
        from pypdf import PdfReader
        original = self.pdf.read_bytes()
        library = TextbookLibrary(self.root)
        library.bind("medical", self.pdf, "医学统计学")
        response = self.client.post("/api/v1/textbooks/medical/excerpt", json={"page": 2})
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual((result["page_start"], result["page_end"]), (2, 3))
        copy = PdfReader(self.root / "textbook-excerpts" / result["file_name"])
        self.assertEqual(len(copy.pages), 2)
        self.assertEqual(copy.page_labels, ["2", "3"])
        self.assertEqual(self.pdf.read_bytes(), original)
        reopened = self.client.post("/api/v1/textbooks/medical/excerpt", json={"page": 2}).json()
        self.assertNotEqual(reopened["file_name"], result["file_name"])
        self.assertEqual(reopened["page_start"], 2)
        self.assertEqual(self.client.post("/api/v1/textbooks/medical/excerpt", json={"page": 4}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/textbooks/medical/excerpt", json={"page": True}).status_code, 422)

    def test_epub_only_reads_manifest_chapters_and_strips_active_content(self):
        book = self.root / "English.epub"
        epub(book)
        library = TextbookLibrary(self.root)
        library.bind("english", book, "English")
        response = self.client.get("/api/v1/textbooks/english/chapter", params={"href": "OEBPS/chapter.xhtml#paired"})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["anchor"], "paired")
        self.assertIn("<sup>2</sup>", data["html"])
        for unsafe in ["<script", "javascript:", "https://", "onerror"]: self.assertNotIn(unsafe, data["html"])
        for href in ["../private.txt", "https://example.org/", "META-INF/container.xml"]:
            self.assertEqual(self.client.get("/api/v1/textbooks/english/chapter", params={"href": href}).status_code, 400)


class QuizReferenceTests(unittest.TestCase):
    def setUp(self):
        self.client, self.repo, self.runtime = install_client(self)
        self.graph = self.repo.current().workspace.graphs[0]
        self.topic = self.graph.topics[0]
        self.ref = StudyReference(id="medical-t", book_id="medical", book_title="医学统计学", section_title="t 检验", pdf_page=68)
        self.topic.metadata["study_references"] = [self.ref.model_dump(mode="json")]
        self.questions = [QuizQuestion(id=f"q{i}", prompt=f"Question {i}", choices=["A", "B", "C", "D"], correct_choice_index=0) for i in range(6)]

    def test_known_reference_is_preserved_in_public_quiz_and_in_review(self):
        from app.agent.tools import public_quiz
        self.questions[0].reference_ids = [self.ref.id]
        service = QuizService(self.runtime.settings, require_prerequisites=False)
        session = service.start_session(self.graph, self.topic.id, 6, questions=self.questions, generator="test")
        public = public_quiz(session).model_dump(mode="json")
        self.assertEqual(public["questions"][0]["study_references"][0]["pdf_page"], 68)
        self.assertNotIn("correct_choice_index", public["questions"][0])
        self.assertFalse(session.questions[0].topic_reference_fallback)
        self.assertTrue(session.questions[1].topic_reference_fallback)
        # A reference edit must not alter the book location saved with an already-created question.
        self.topic.metadata["study_references"] = []
        reviews = service.grade_session(self.graph, session, {})[3]
        self.assertEqual(reviews[0].study_references, [self.ref])

    def test_invented_reference_is_rejected_and_old_questions_get_labeled_topic_reading(self):
        service = QuizService(self.runtime.settings, require_prerequisites=False)
        self.questions[0].reference_ids = ["fabricated-page"]
        with self.assertRaisesRegex(ValueError, "Unknown textbook reference"):
            service.start_session(self.graph, self.topic.id, 6, questions=self.questions, generator="test")
        self.questions[0].reference_ids = []
        hydrated = service.attach_references(self.graph, self.topic.id, self.questions)
        self.assertEqual(hydrated[0].study_references, [self.ref])
        self.assertTrue(hydrated[0].topic_reference_fallback)
        self.assertEqual(self.questions[0].study_references, [])
