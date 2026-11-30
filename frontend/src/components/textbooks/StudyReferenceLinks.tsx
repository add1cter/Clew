import { lazy, Suspense, useRef, useState } from "react";
import type { StudyReference } from "../../lib/types";
import type { AppCopy } from "../../lib/appCopy";
import "./textbooks.css";

const TextbookReader = lazy(() => import("./TextbookReader"));

export function StudyReferenceLinks({ references, topicFallback = false, copy }: {
  references?: StudyReference[]; topicFallback?: boolean; copy: AppCopy;
}) {
  const [opened, setOpened] = useState<StudyReference | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [failedReference, setFailedReference] = useState<StudyReference | null>(null);
  const details = useRef<HTMLDetailsElement | null>(null);
  const text = copy.quiz.textbook;
  if (!references?.length) return null;
  async function openReference(ref: StudyReference, original = false) {
    setError(""); setNotice(""); setFailedReference(null);
    if (!window.clewDesktop?.openTextbook) { setOpened(ref); return; }
    try {
      const result = await window.clewDesktop.openTextbook(ref.book_id, !original && ref.pdf_page ? ref.pdf_page : undefined);
      if (!original && ref.pdf_page && (!result || !result.excerpt || result.page_start !== ref.pdf_page)) throw new Error(text.restartForPages);
      setOpened(null);
      setNotice(result?.excerpt ? `${text.excerptOpened} · PDF ${result.page_start}–${result.page_end}` : `${text.opened} · ${original ? text.original : ref.section_title}`);
      if (details.current) details.current.open = false;
    } catch (cause) { setFailedReference(ref); setError(`${text.error}：${String(cause instanceof Error ? cause.message : cause)}`); }
  }
  return <div className="studyReferenceLinks">
    <details ref={details}>
    <summary>{text.view} <small>· {references.length}</small></summary>
    <span className="studyReferenceScope">{topicFallback ? text.topicReading : text.questionReading}</span>
    <div className="studyReferenceButtons">{references.map(ref => <div key={ref.id} className="studyReferenceRow"><button type="button"
      onClick={() => void openReference(ref)} className="studyReferenceButton"
      aria-label={`${text.view} · ${ref.book_title} · ${ref.section_title}${ref.pdf_page ? ` · ${text.page} ${ref.pdf_page}` : ""}`}>
      <span>{window.clewDesktop?.openTextbook ? text.external : text.view} ↗</span> {ref.book_title} · {ref.section_title}{ref.pdf_page ? ` · PDF ${ref.pdf_page}` : ""}
    </button>{window.clewDesktop?.openTextbook && <><button type="button" className="studyReferenceInline" onClick={() => void openReference(ref, true)}>{text.original}</button><button type="button" className="studyReferenceInline" onClick={() => setOpened(ref)}>{text.inline}</button></>}</div>)}</div>
    </details>
    {notice && <small className="studyReferenceNotice" role="status">{notice}</small>}
    {error && <p role="alert" className="textbookError">{error} <button className="studyReferenceInline" type="button" onClick={() => setOpened(failedReference ?? references[0])}>{text.relinkHelp}</button></p>}
    {opened && <Suspense fallback={<p role="status">{text.loading}</p>}>
      <TextbookReader key={opened.id} reference={opened} copy={copy} onClose={() => setOpened(null)}/>
    </Suspense>}
  </div>;
}
