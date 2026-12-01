from __future__ import annotations

import json
import asyncio
from random import SystemRandom
from typing import TYPE_CHECKING

from app.agent.context import graph_context
from app.agent.contracts import CLOSURE_QUIZ_TOOLS, TOOL_MODELS, ClosureQuizDraft, InlineQuizDraft, ProposalDraft, QuestionDraft
from app.models.domain import AgentActivity, AgentQuestion, ChatMessage, InlineChatQuiz, QuizQuestion, TopicQuizSessionPublic
from app.services.proposal_service import ProposalService
from app.services.quiz_service import QuizService
from app.services.textbook_service import TextbookLibrary

if TYPE_CHECKING:
    from app.agent.runtime import AgentRun, AgentRuntime


LABELS = {
    "read_graph": "Reading your graph",
    "read_topic": "Reading the topic",
    "read_study_reference": "Reading the linked textbook",
    "propose_ingest": "Preparing a graph proposal",
    "propose_expand": "Preparing a graph proposal",
    "ask_question": "Waiting for your answer",
    "present_quiz": "Waiting for your answer",
    "create_closure_quiz": "Preparing your test",
}


def public_quiz(session) -> TopicQuizSessionPublic:
    public = TopicQuizSessionPublic.model_validate(session.model_dump(mode="json"))
    for question in public.questions:
        question.explanation = ""
    return public


async def execute_tool(runtime: AgentRuntime, run: AgentRun, tool: str, call_id: str, raw_arguments: str) -> str:
    """Run one Clew tool call and return its function_call_output text. Results are
    idempotent per call id, so a replayed call never repeats a side effect."""
    canonical = json.dumps({"tool": tool, "arguments": raw_arguments}, sort_keys=True, ensure_ascii=False)
    cached = runtime.store.tool_result(call_id, run.thread_key, canonical)
    if cached is not None:
        return cached["output"]
    message = ChatMessage(id=f"tool-{call_id}", role="assistant", content="", model=run.model,
                          activity=AgentActivity(id=call_id, tool=tool, status="running", detail=LABELS.get(tool, tool)))
    try:
        if tool not in LABELS:
            raise ValueError("Unknown Clew tool.")
        if run.quiz_topic_id and tool not in CLOSURE_QUIZ_TOOLS:
            raise ValueError("This turn can only prepare the requested completion test.")
        try:
            arguments = json.loads(raw_arguments or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError(f"Tool arguments are not valid JSON: {exc}") from exc
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be a JSON object.")
        parsed = TOOL_MODELS[tool].model_validate(arguments) if tool in TOOL_MODELS else None
        runtime.publish_message(run, message)
        graph = runtime.repository.graph(run.graph_id)
        if tool == "read_graph":
            if arguments:
                raise ValueError("read_graph takes no arguments.")
            result = graph_context(graph)
        elif tool == "read_topic":
            if set(arguments) != {"topic_id"}:
                raise ValueError("read_topic requires only topic_id.")
            topic = next((t for t in graph.topics if t.id == arguments["topic_id"]), None)
            if topic is None:
                raise ValueError("Topic not found in this conversation's graph.")
            result = {"graph_version": graph.version, "topic": topic.model_dump(mode="json"),
                      "study_references": [ref.model_dump(mode="json") for ref in topic.study_references],
                      "closure": QuizService(runtime.settings, require_prerequisites=runtime.repository.current().workspace.config.require_prerequisite_closure_for_completion).build_closure_status(graph, topic.id).model_dump(mode="json")}
        elif tool == "read_study_reference":
            reference = next((ref for topic in graph.topics for ref in topic.study_references
                              if ref.id == parsed.reference_id), None)
            if reference is None:
                raise ValueError("Unknown study reference in this graph.")
            try:
                result = await asyncio.to_thread(TextbookLibrary(runtime.settings.db_path.parent).reference_text,
                                                 reference, parsed.offset)
            except OSError as exc:
                raise ValueError("The linked textbook is unavailable. Link its local file in View textbook first.") from exc
            run.textbook_reads.setdefault(reference.id, []).append(result["text"])
        elif tool in {"propose_ingest", "propose_expand"}:
            assert isinstance(parsed, ProposalDraft)
            proposal = ProposalService().prepare(graph, parsed, tool=tool, proposal_id=f"prop-{call_id}",
                prompt=run.request.prompt, model=run.model, use_grounding=run.web_searched)
            message.proposal = proposal
            message.action = tool
            result = {"status": "awaiting_review", "proposal_id": proposal.proposal_envelope.proposal_id,
                      "base_graph_version": graph.version, "preview": proposal.apply_plan.preview.model_dump(),
                      "message": "The proposal is ready in Clew. The user must accept it before the graph changes."}
        elif tool in {"ask_question", "present_quiz"}:
            interaction_id = f"question-{call_id}"
            if isinstance(parsed, QuestionDraft):
                message.question = AgentQuestion(interaction_id=interaction_id, question=parsed.question, choices=parsed.choices)
            else:
                assert isinstance(parsed, InlineQuizDraft)
                message.inline_quiz = InlineChatQuiz(interaction_id=interaction_id, question=parsed.question,
                                                     choices=parsed.choices, correct_index=parsed.correct_index)
            run.awaiting_answer = True
            result = {"status": "awaiting_answer", "interaction_id": interaction_id,
                      "message": "The card is ready. Clew will send the learner's answer in a separate turn."}
        elif tool == "create_closure_quiz":
            assert isinstance(parsed, ClosureQuizDraft)
            if run.quiz_topic_id and parsed.topic_id != run.quiz_topic_id:
                raise ValueError("The test must be for the requested topic.")
            config = runtime.repository.current().workspace.config
            count = run.quiz_count or config.quiz_question_count
            questions = [QuizQuestion(id=f"{call_id}-{index}", prompt=q.prompt, choices=q.choices,
                         correct_choice_index=q.correct_choice_index, explanation=q.explanation, reference_ids=q.reference_ids,
                         skill=q.skill, source=q.source)
                         for index, q in enumerate(parsed.questions)]
            for question in questions:
                if question.source is not None:
                    source = question.source
                    chunks = run.textbook_reads.get(source.reference_id, [])
                    locator = " ".join(source.locator.split()).casefold()
                    if source.reference_id not in question.reference_ids or not any(
                            locator in " ".join(chunk.split()).casefold() for chunk in chunks):
                        raise ValueError("An adaptation must cite a reference read in this turn and an exact heading/table label in its returned text.")
            if run.quiz_mode == "advanced":
                skills = {question.skill for question in questions}
                if any(question.source is None or not question.explanation.strip() or question.skill == "concept" for question in questions):
                    raise ValueError("Advanced practice needs textbook adaptations with reasoning explanations and applied skills for every question.")
                if len(skills) < 3 or sum(question.skill in {"method", "calculation", "critique"} for question in questions) * 2 < count:
                    raise ValueError("Advanced practice must cover at least three applied skills, with at least half testing method, calculation or critique.")
            session = QuizService(runtime.settings, require_prerequisites=config.require_prerequisite_closure_for_completion).start_session(graph, parsed.topic_id, count, questions=questions, generator=run.model, quiz_mode=run.quiz_mode)
            if run.quiz_mode == "advanced":
                # Shuffle once at creation, preserving the answer by its content.
                # Retakes use the cached order rather than reshuffling a saved bank.
                random = SystemRandom()
                positions = [index % 4 for index in range(count)]
                random.shuffle(positions)
                for question, position in zip(session.questions, positions):
                    correct = question.choices[question.correct_choice_index]
                    distractors = [choice for index, choice in enumerate(question.choices)
                                   if index != question.correct_choice_index]
                    random.shuffle(distractors)
                    distractors.insert(position, correct)
                    question.choices = distractors
                    question.correct_choice_index = position
            session.session_id = f"quiz-{call_id}"
            runtime.repository.save_quiz_session(session)
            run.quiz_session = session
            message.closure_quiz = public_quiz(session)
            result = {"status": "ready", "session_id": session.session_id, "topic_id": session.topic_id,
                      "question_count": session.question_count, "quiz_mode": session.quiz_mode,
                      "message": "The learner answers in Clew. Advanced practice records a score only; standard tests can award completion."}
        else:
            raise ValueError("Unknown Clew tool.")
        message.activity.status = "completed"
        runtime.publish_message(run, message)
        output = json.dumps(result, ensure_ascii=False)
    except Exception as exc:
        message.activity.status = "failed"
        message.activity.detail = str(exc)
        for widget in (message.question, message.inline_quiz):
            if widget and widget.status == "pending":
                widget.status = "interrupted"
        runtime.publish_message(run, message)
        output = json.dumps({"error": str(exc)}, ensure_ascii=False)
    runtime.store.save_tool_result(call_id, run.thread_key, canonical, {"output": output})
    return output
