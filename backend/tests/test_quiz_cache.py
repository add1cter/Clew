import asyncio
from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import AsyncMock

from agent_test_support import install_client
from app.models.domain import QuizQuestion
from app.services.quiz_service import QuizService
from app.services.repository import GraphRepository


class QuizCacheTests(unittest.TestCase):
    def setUp(self):
        self.client, self.repo, self.runtime = install_client(self)
        self.graph_id = self.repo.current().workspace.graphs[0].graph_id
        self.topic_id = self.repo.graph(self.graph_id).topics[0].id
        self.start_url = f"/api/v1/graphs/{self.graph_id}/topics/{self.topic_id}/quiz/start"
        self.submit_url = f"/api/v1/graphs/{self.graph_id}/topics/{self.topic_id}/quiz/submit"
        self.generations = 0

        async def generate(graph_id, topic_id, count, model, quiz_mode="standard"):
            self.generations += 1
            await asyncio.sleep(.01)
            questions = [QuizQuestion(id=f"q{self.generations}-{i}", prompt=f"Set {self.generations}, question {i}",
                choices=["A", "B", "C", "D"], correct_choice_index=0) for i in range(count)]
            return QuizService(self.runtime.settings, require_prerequisites=False).start_session(
                self.repo.graph(graph_id), topic_id, count, questions=questions, generator="test-generator", quiz_mode=quiz_mode)

        self.runtime.generate_closure_quiz = AsyncMock(side_effect=generate)

    def start(self, **body):
        response = self.client.post(self.start_url, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["session"]

    def test_questions_survive_submission_and_new_attempt_gets_a_fresh_single_use_session(self):
        first = self.start()
        self.assertEqual(self.start()["session_id"], first["session_id"])
        answers = [{"question_id": item["id"], "choice_index": 0} for item in first["questions"]]
        response = self.client.post(self.submit_url, json={"session_id": first["session_id"], "answers": answers})
        self.assertEqual(response.status_code, 200, response.text)
        second = self.start()
        self.assertNotEqual(second["session_id"], first["session_id"])
        self.assertEqual(second["questions"], first["questions"])
        self.assertEqual(self.runtime.generate_closure_quiz.await_count, 1)
        self.assertNotIn("correct_choice_index", second["questions"][0])
        duplicate = self.client.post(self.submit_url, json={"session_id": first["session_id"], "answers": answers})
        self.assertEqual(duplicate.status_code, 404)
        restarted = GraphRepository(self.repo._db_path)
        self.assertIsNotNone(restarted.cached_quiz_questions(self.graph_id, self.topic_id, "en", len(first["questions"])))

    def test_only_explicit_regeneration_replaces_saved_questions(self):
        first = self.start()
        second = self.start(regenerate=True)
        self.assertEqual(self.runtime.generate_closure_quiz.await_count, 2)
        self.assertNotEqual(first["questions"], second["questions"])
        self.assertEqual(self.start()["questions"], second["questions"])
        with self.assertRaises(KeyError): self.repo.quiz_session(first["session_id"])

    def test_manual_completion_preserves_advanced_evidence_and_returns_a_basic_result(self):
        advanced = self.start(quiz_mode="advanced")
        response = self.client.post(self.submit_url, json={"session_id": advanced["session_id"], "answers": []})
        self.assertEqual(response.status_code, 200, response.text)
        advanced_id = response.json()["attempt"]["id"]
        route = f"/api/v1/graphs/{self.graph_id}/topics/{self.topic_id}/mark-finished"
        response = self.client.post(route)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["attempt"]["quiz_mode"], "standard")
        self.assertTrue(any(a.id == advanced_id for a in self.repo.graph(self.graph_id).quiz_attempts))

    def test_failed_regeneration_keeps_the_existing_quiz(self):
        first = self.start()
        self.runtime.generate_closure_quiz.side_effect = ValueError("Cannot generate")
        self.assertEqual(self.client.post(self.start_url, json={"regenerate": True}).status_code, 400)
        self.assertEqual(self.start()["session_id"], first["session_id"])

    def test_concurrent_open_requests_generate_only_once(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            sessions = list(executor.map(lambda _: self.start(), range(2)))
        self.assertEqual(sessions[0]["session_id"], sessions[1]["session_id"])
        self.assertEqual(self.runtime.generate_closure_quiz.await_count, 1)

    def test_existing_unsubmitted_sessions_are_migrated_into_the_question_bank(self):
        first = self.start()
        with self.repo._connect() as conn: conn.execute("DROP TABLE quiz_question_banks")
        restarted = GraphRepository(self.repo._db_path)
        cached = restarted.cached_quiz_questions(self.graph_id, self.topic_id, "en", len(first["questions"]))
        self.assertEqual([question.prompt for question in cached.questions], [question["prompt"] for question in first["questions"]])
        self.assertIsNone(restarted.cached_quiz_questions(self.graph_id, self.topic_id, "zh-CN", len(first["questions"])))

    def test_modes_keep_independent_banks_sessions_and_regeneration(self):
        basic = self.start()
        advanced = self.start(quiz_mode="advanced")
        self.assertEqual(advanced["quiz_mode"], "advanced")
        self.assertNotEqual(advanced["questions"], basic["questions"])
        self.assertEqual(self.start()["session_id"], basic["session_id"])
        self.assertEqual(self.start(quiz_mode="advanced")["session_id"], advanced["session_id"])
        new = self.start(quiz_mode="advanced", regenerate=True)
        self.assertNotEqual(new["session_id"], advanced["session_id"])
        self.assertEqual(self.start()["session_id"], basic["session_id"])
        restarted = GraphRepository(self.repo._db_path)
        self.assertEqual(restarted.cached_quiz_questions(self.graph_id, self.topic_id, "en", len(new["questions"]), "advanced").session_id, new["session_id"])

    def test_advanced_attempt_neither_overwrites_basic_result_nor_changes_topic_state(self):
        basic = self.start()
        response = self.client.post(self.submit_url, json={"session_id": basic["session_id"], "answers": [
            {"question_id": q["id"], "choice_index": 0} for q in basic["questions"]]})
        self.assertEqual(response.status_code, 200, response.text)
        basic_id = response.json()["attempt"]["id"]
        advanced = self.start(quiz_mode="advanced")
        response = self.client.post(self.submit_url, json={"session_id": advanced["session_id"], "answers": []})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()["awarded_state"])
        self.assertFalse(response.json()["attempt"]["closure_awarded"])
        graph = self.repo.graph(self.graph_id)
        self.assertEqual(next(t for t in graph.topics if t.id == self.topic_id).state, "solid")
        self.assertEqual(response.json()["closure_status"]["latest_attempt"]["id"], basic_id)
        self.assertEqual({a.quiz_mode for a in graph.quiz_attempts if a.topic_id == self.topic_id}, {"standard", "advanced"})
        self.assertEqual(self.start(quiz_mode="advanced")["questions"], advanced["questions"])
        self.assertEqual(self.runtime.generate_closure_quiz.await_count, 2)
