import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from app.agent.runtime import AgentRun
from app.agent.tools import execute_tool, public_quiz
from app.core.config import Settings
from app.models.domain import GraphChatRequest, StudyReference
from app.services.repository import GraphRepository
from app.services.textbook_service import TextbookLibrary
from fake_chatgpt import FakeChatGPT, fake_runtime
from test_textbook_links import epub, pdf


class AdvancedQuizTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clew-advanced-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = GraphRepository(self.root / "state.sqlite3")
        self.runtime = fake_runtime(Settings(db_path=self.repo._db_path), self.repo, FakeChatGPT())
        self.addAsyncCleanup(self.runtime.close)
        self.graph = self.repo.current().workspace.graphs[0]
        self.topic = self.graph.topics[0]
        self.ref = StudyReference(id="english-case", book_id="english", book_title="English book",
                                  section_title="Paired t test", epub_href="OEBPS/chapter.xhtml#paired")
        self.topic.metadata["study_references"] = [self.ref.model_dump(mode="json")]
        self.book = self.root / "English.epub"
        epub(self.book)
        self.library = TextbookLibrary(self.root)
        self.library.bind("english", self.book, "English book")
        self.run = AgentRun(id="advanced-test", graph_id=self.graph.graph_id, session_id=None,
                            request=GraphChatRequest(prompt="Advanced"), model="test-model",
                            done=asyncio.get_running_loop().create_future(), quiz_topic_id=self.topic.id,
                            quiz_count=6, quiz_mode="advanced")
        self.counter = 0

    async def tool(self, name, arguments):
        self.counter += 1
        return json.loads(await execute_tool(self.runtime, self.run, name, f"call-{self.counter}", json.dumps(arguments)))

    def questions(self):
        return [{"prompt": f"Case application {i}", "choices": ["A", "B", "C", "D"],
                 "correct_choice_index": 1, "explanation": "Reasoning and verified calculation; A, C and D violate the stated conditions.",
                 "skill": ["method", "calculation", "interpretation", "critique", "calculation", "method"][i],
                 "reference_ids": [self.ref.id], "source": {"kind": "adapted", "reference_id": self.ref.id,
                 "locator": "Paired t test"}} for i in range(6)]

    async def test_only_read_graph_references_can_support_adaptations_and_public_answers_stay_private(self):
        questions = self.questions()
        rejected = await self.tool("create_closure_quiz", {"topic_id": self.topic.id, "questions": questions})
        self.assertIn("error", rejected)
        self.assertIsNone(self.run.quiz_session)
        unknown = await self.tool("read_study_reference", {"reference_id": "other-graph-reference"})
        self.assertIn("error", unknown)
        read = await self.tool("read_study_reference", {"reference_id": self.ref.id})
        self.assertIn("Paired t test", read["text"])
        for forbidden in [str(self.root), "alert(", "https://example.org"]:
            self.assertNotIn(forbidden, json.dumps(read))
        self.assertGreater(read["omitted_images"], 0)
        questions[0]["source"]["locator"] = "Exercise 999"
        invented = await self.tool("create_closure_quiz", {"topic_id": self.topic.id, "questions": questions})
        self.assertIn("error", invented)
        questions = self.questions()
        result = await self.tool("create_closure_quiz", {"topic_id": self.topic.id, "questions": questions})
        self.assertEqual(result["quiz_mode"], "advanced")
        public = public_quiz(self.run.quiz_session).model_dump(mode="json")
        self.assertTrue(all(not q["explanation"] and "correct_choice_index" not in q for q in public["questions"]))
        self.assertEqual(public["questions"][0]["source"]["locator"], "Paired t test")
        self.assertTrue(all(q.choices[q.correct_choice_index] == "B" for q in self.run.quiz_session.questions))
        positions = [q.correct_choice_index for q in self.run.quiz_session.questions]
        self.assertEqual(set(positions), {0, 1, 2, 3})
        self.assertLessEqual(max(positions.count(i) for i in range(4)) - min(positions.count(i) for i in range(4)), 1)
        self.assertIsNotNone(self.repo.cached_quiz_questions(self.graph.graph_id, self.topic.id, "en", 6, "advanced"))
        self.assertIsNone(self.repo.cached_quiz_questions(self.graph.graph_id, self.topic.id, "en", 6))

    async def test_advanced_quiz_rejects_definition_only_questions_and_empty_reasoning(self):
        await self.tool("read_study_reference", {"reference_id": self.ref.id})
        questions = self.questions()
        for question in questions:
            question["skill"] = "concept"
        result = await self.tool("create_closure_quiz", {"topic_id": self.topic.id, "questions": questions})
        self.assertIn("error", result)
        questions = self.questions()
        questions[0]["explanation"] = ""
        self.assertIn("error", await self.tool("create_closure_quiz", {"topic_id": self.topic.id, "questions": questions}))

    async def test_scanned_pdf_and_missing_book_fail_explicitly(self):
        book = self.root / "scanned.pdf"
        pdf(book)
        self.library.bind("scanned", book, "Scanned")
        reference = StudyReference(id="scan", book_id="scanned", book_title="Scanned", section_title="Page", pdf_page=1)
        with self.assertRaisesRegex(ValueError, "no usable text"):
            self.library.reference_text(reference)
        self.book.unlink()
        result = await self.tool("read_study_reference", {"reference_id": self.ref.id})
        self.assertIn("error", result)
        self.assertNotIn(str(self.root), json.dumps(result))

    async def test_long_reference_is_paged_and_invalid_offsets_are_rejected(self):
        from unittest.mock import patch
        # Read a real EPUB through the tool; changing the entry simulates a long chapter.
        original = TextbookLibrary.read_entry

        def entry(archive, name):
            if name == "OEBPS/chapter.xhtml":
                return ('<html><body><h1>Case</h1><p>' + 'data ' * 5000 + '</p></body></html>').encode()
            return original(archive, name)

        with patch.object(TextbookLibrary, "read_entry", side_effect=entry):
            first = await self.tool("read_study_reference", {"reference_id": self.ref.id})
            self.assertEqual(first["next_offset"], 14000)
            second = await self.tool("read_study_reference", {"reference_id": self.ref.id, "offset": first["next_offset"]})
            self.assertIsNone(second["next_offset"])
            self.assertEqual(len(first["text"]) + len(second["text"]), first["total_characters"])
            self.assertIn("error", await self.tool("read_study_reference", {"reference_id": self.ref.id, "offset": 99999}))
