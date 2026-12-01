import React from "react";

import { Modal } from "../ui/Modal";
import { StudyReferenceLinks } from "../textbooks/StudyReferenceLinks";

import type { AppCopy } from "../../lib/appCopy";
import { renderDisplayText } from "../../lib/appUiHelpers";
import type { QuizMode, QuizQuestionReview, QuizQuestionSource, QuizSkill, StudyReference, Topic, TopicQuizSession } from "../../lib/types";

function QuestionSource({ item, copy }: { item: { source?: QuizQuestionSource | null; skill?: QuizSkill; study_references?: StudyReference[] }; copy: AppCopy }) {
  if (!item.source) return null;
  const reference = item.study_references?.find(ref => ref.id === item.source?.reference_id);
  return <div className="quizSource">{item.skill ? <span>{copy.quiz.skills[item.skill]} · </span> : null}
    {copy.quiz.adaptedFrom} {reference?.book_title} · {item.source.locator}</div>;
}

export function QuizDialog({
  session,
  modalRef,
  closeButtonRef,
  selectedTopic,
  closeModal,
  error,
  reviews,
  answers,
  setAnswers,
  loading,
  submitQuiz,
  regenerateQuiz,
  switchQuizMode,
  copy,
}: {
  session: TopicQuizSession | null;
  modalRef: React.RefObject<HTMLDivElement | null>;
  closeButtonRef: React.RefObject<HTMLButtonElement | null>;
  selectedTopic: Topic | null;
  closeModal: () => void;
  error: string | null;
  reviews: QuizQuestionReview[] | null;
  answers: Record<string, number>;
  setAnswers: React.Dispatch<React.SetStateAction<Record<string, number>>>;
  loading: boolean;
  submitQuiz: () => Promise<void>;
  regenerateQuiz?: () => Promise<void>;
  switchQuizMode?: (mode: QuizMode) => Promise<void>;
  copy: AppCopy;
}): React.JSX.Element | null {
  const [confirmRegenerate, setConfirmRegenerate] = React.useState(false);
  React.useEffect(() => { setConfirmRegenerate(false); }, [session?.session_id]);
  if (!session) return null;

  const answered = Object.keys(answers).length;
  const topicReferences = selectedTopic?.study_references ?? selectedTopic?.metadata?.study_references as StudyReference[] | undefined;
  return (
    <Modal
      id="quiz-dialog"
      modalRef={modalRef}
      closeButtonRef={closeButtonRef}
      title={session.quiz_mode === "advanced" ? copy.quiz.advancedTitle : copy.quiz.title}
      description={selectedTopic?.title ?? copy.quiz.selectedTopic}
      meta={<>
        {switchQuizMode ? <div className="quizModePicker" role="group" aria-label={copy.quiz.title}>
          {(["standard", "advanced"] as const).map(mode => <button className="uiButton" type="button" key={mode}
            aria-pressed={(session.quiz_mode ?? "standard") === mode} disabled={loading || (session.quiz_mode ?? "standard") === mode}
            onClick={() => void switchQuizMode(mode)}>{copy.quiz[mode]}</button>)}
        </div> : null}
        {session.quiz_mode === "advanced" ? <p className="quizPracticeHelp">{copy.quiz.advancedHelp}</p> : null}
        {regenerateQuiz ? <div className="quizRegenerate">
        {confirmRegenerate ? <><small>{copy.quiz.regenerateConfirm}</small>
          <button className="uiButton" disabled={loading} type="button" onClick={() => void regenerateQuiz().then(() => setConfirmRegenerate(false))}>
            {loading ? copy.quiz.regenerating : copy.quiz.regenerateAccept}</button>
          <button className="uiButton" disabled={loading} type="button" onClick={() => setConfirmRegenerate(false)}>{copy.quiz.keepQuestions}</button></>
          : <button className="studyReferenceInline" disabled={loading} type="button" onClick={() => setConfirmRegenerate(true)}>{copy.quiz.regenerate}</button>}
      </div> : null}</>}
      closeLabel={copy.quiz.closeQuiz}
      onClose={closeModal}
      size="lg"
      footer={reviews ? undefined : <>
        <span className="uiModalFooterStart uiHelp">{answered} / {session.questions.length} · {session.generator}</span>
        <button className="uiButton uiButtonPrimary" disabled={loading} onClick={() => void submitQuiz()} type="button">
          {loading ? copy.quiz.submitting : copy.quiz.submit}
        </button>
      </>}
    >
      {error ? <div className="inlineNotice inlineNoticeError">{error}</div> : null}
      {reviews ? <p className="quizPracticeHelp">{copy.quiz.resultSummary(reviews.filter(review => review.was_correct).length, reviews.length)}</p> : null}
      {reviews ? (
        <ol className="quizList">
          {reviews.map((review) => (
            <li key={review.question_id} className="quizItem">
              <div className="quizPrompt">{renderDisplayText(review.prompt)}</div>
              <QuestionSource item={review} copy={copy}/>
              <div className={`quizVerdict ${review.was_correct ? "quizVerdictGood" : "quizVerdictBad"}`}>
                {review.was_correct ? copy.quiz.correct : copy.quiz.incorrect} · {renderDisplayText(copy.quiz.correctAnswer(review.correct_choice))}
              </div>
              {!review.was_correct && review.selected_choice ? <div className="quizNote">{renderDisplayText(copy.quiz.yourAnswer(review.selected_choice))}</div> : null}
              {review.explanation ? <div className="quizNote">{renderDisplayText(review.explanation)}</div> : null}
              <StudyReferenceLinks references={review.study_references?.length ? review.study_references : topicReferences}
                topicFallback={!review.study_references?.length || review.topic_reference_fallback} copy={copy}/>
            </li>
          ))}
        </ol>
      ) : (
        <ol className="quizList">
          {session.questions.map((question) => (
            <li key={question.id} className="quizItem">
              <div className="quizPrompt">{renderDisplayText(question.prompt)}</div>
              <QuestionSource item={question} copy={copy}/>
              <div className="quizChoices">
                {question.choices.map((choice: string, index: number) => (
                  <button
                    key={`${question.id}-${index}`}
                    className={answers[question.id] === index ? "quizChoice quizChoiceSelected" : "quizChoice"}
                    onClick={() => setAnswers((current) => ({ ...current, [question.id]: index }))}
                    type="button"
                    aria-pressed={answers[question.id] === index}
                  >
                    {renderDisplayText(choice)}
                  </button>
                ))}
              </div>
              <StudyReferenceLinks references={question.study_references?.length ? question.study_references : topicReferences}
                topicFallback={!question.study_references?.length || question.topic_reference_fallback} copy={copy}/>
            </li>
          ))}
        </ol>
      )}
    </Modal>
  );
}
