import { useEffect, useRef, useState } from "react";
import { getDocument, GlobalWorkerOptions, PDFDataRangeTransport, type PDFDocumentProxy, type RenderTask } from "pdfjs-dist";
import { API_BASE } from "../../lib/api";
import { apiFetch, readErrorMessage } from "../../lib/apiRequest";
import type { StudyReference } from "../../lib/types";
import type { AppCopy } from "../../lib/appCopy";

GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).href;
type BookInfo = { format: "pdf" | "epub"; page_count?: number; file_size?: number; chapters?: Array<{ href: string; title: string }> };

export default function TextbookReader({ reference, copy, onClose }: {
  reference: StudyReference; copy: AppCopy; onClose: () => void;
}) {
  const text = copy.quiz.textbook;
  const base = `${API_BASE}/api/v1/textbooks/${encodeURIComponent(reference.book_id)}`;
  const [info, setInfo] = useState<BookInfo | null>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(reference.pdf_page ?? 1);
  const [zoom, setZoom] = useState(1);
  const [href, setHref] = useState(reference.epub_href ?? "");
  const [html, setHtml] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const article = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let disposed = false;
    setLoading(true); setError(""); setInfo(null); setPdf(null);
    let task: ReturnType<typeof getDocument> | undefined;
    const controller = new AbortController();
    (async () => {
      const response = await apiFetch(base, { signal: controller.signal });
      if (!response.ok) throw new Error(await readErrorMessage(response, text.unavailable));
      const next = await response.json() as BookInfo;
      if (disposed) return;
      setInfo(next);
      if (next.format === "pdf") {
        if (!reference.pdf_page || reference.pdf_page > (next.page_count ?? 0)) throw new Error(text.invalidPage);
        const loadRange = async (begin: number, end: number) => {
          const part = await apiFetch(`${base}/pdf`, { headers: { Range: `bytes=${begin}-${end - 1}` }, signal: controller.signal });
          if (part.status !== 206) { void part.body?.cancel(); throw new Error(text.error); }
          return new Uint8Array(await part.arrayBuffer());
        };
        const initial = await loadRange(0, Math.min(next.file_size ?? 0, 262144));
        if (disposed) return;
        class LocalPdfTransport extends PDFDataRangeTransport {
          requestDataRange(begin: number, end: number) {
            void loadRange(begin, end).then(data => { if (!disposed) this.onDataRange(begin, data); })
              .catch(cause => { if (!disposed) { setError(`${text.error}：${String(cause.message ?? cause)}`); void task?.destroy(); } });
          }
          abort() { controller.abort(); }
        }
        const transport = new LocalPdfTransport(next.file_size!, initial, false);
        const assets = new URL("/pdfjs-assets/", window.location.href).href;
        task = getDocument({ range: transport,
          disableAutoFetch: true, disableStream: true, rangeChunkSize: 262144,
          cMapUrl: `${assets}cmaps/`, cMapPacked: true, standardFontDataUrl: `${assets}standard_fonts/`,
          wasmUrl: `${assets}wasm/` });
        const document = await task.promise;
        if (!disposed) setPdf(document);
      } else {
        if (!reference.epub_href || !next.chapters?.some(chapter => chapter.href === reference.epub_href?.split("#")[0]))
          throw new Error(text.error);
      }
    })().catch(cause => { if (!disposed) setError(`${text.error}：${String(cause.message ?? cause)}`); })
      .finally(() => { if (!disposed) setLoading(false); });
    return () => { disposed = true; controller.abort(); void task?.destroy(); };
  }, [base, reference.pdf_page, reference.epub_href, revision]);

  useEffect(() => {
    if (!pdf || !canvas.current) return;
    let disposed = false;
    let render: RenderTask | undefined;
    setLoading(true); setError("");
    (async () => {
      const sheet = await pdf.getPage(page);
      if (disposed || !canvas.current) return;
      const viewport = sheet.getViewport({ scale: 1.35 * zoom });
      canvas.current.width = viewport.width; canvas.current.height = viewport.height;
      render = sheet.render({ canvas: canvas.current, viewport });
      await render.promise;
    })().catch(cause => { if (!disposed) setError(`${text.error}：${String(cause.message ?? cause)}`); })
      .finally(() => { if (!disposed) setLoading(false); });
    return () => { disposed = true; render?.cancel(); };
  }, [pdf, page, zoom]);

  useEffect(() => {
    if (info?.format !== "epub" || !href) return;
    let disposed = false;
    const controller = new AbortController();
    setLoading(true); setError("");
    apiFetch(`${base}/chapter?href=${encodeURIComponent(href)}`, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(await readErrorMessage(response, text.error));
      const chapter = await response.json() as { html: string; anchor: string };
      if (disposed) return;
      setHtml(chapter.html);
      if (chapter.anchor) requestAnimationFrame(() => article.current?.querySelector(`#${CSS.escape(chapter.anchor)}`)?.scrollIntoView({ block: "start" }));
    }).catch(cause => { if (!disposed) setError(`${text.error}：${String(cause.message ?? cause)}`); })
      .finally(() => { if (!disposed) setLoading(false); });
    return () => { disposed = true; controller.abort(); };
  }, [info, href, base]);

  async function linkFile() {
    setError("");
    try {
      if (!window.clewDesktop?.chooseTextbook) throw new Error(text.desktopOnly);
      const path = await window.clewDesktop.chooseTextbook();
      if (!path) return;
      const response = await apiFetch(`${base}/binding`, { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_path: path, title: reference.book_title }) });
      if (!response.ok) throw new Error(await readErrorMessage(response, text.error));
      setRevision(value => value + 1);
    } catch (cause) { setError(String(cause instanceof Error ? cause.message : cause)); }
  }

  return <section className="textbookReader" aria-label={reference.book_title}>
    <div className="textbookToolbar"><strong>{reference.book_title}</strong>
      <button type="button" onClick={() => void linkFile()}>{info ? text.relink : text.linkFile}</button>
      <button type="button" onClick={onClose}>{text.close}</button></div>
    <p className="textbookLocation">{reference.section_title}</p>
    {info?.format === "pdf" && <div className="textbookToolbar">
      <button type="button" disabled={page <= 1 || !pdf} onClick={() => setPage(value => value - 1)}>{text.previous}</button>
      <label>{text.page} <input type="number" min={1} max={info.page_count} value={page} onChange={event => {
        const value = Number(event.target.value); if (Number.isInteger(value) && value >= 1 && value <= (info.page_count ?? 0)) setPage(value);
      }}/></label><span>/ {info.page_count}</span>
      <button type="button" disabled={page >= (info.page_count ?? 0) || !pdf} onClick={() => setPage(value => value + 1)}>{text.next}</button>
      <label>{text.zoom} <select value={zoom} onChange={event => setZoom(Number(event.target.value))}>
        {[.75, 1, 1.5, 2].map(value => <option key={value} value={value}>{value * 100}%</option>)}
      </select></label>
    </div>}
    {info?.format === "epub" && <label className="textbookChapter">{text.chapter} <select value={href.split("#")[0]} onChange={event => setHref(event.target.value)}>
      {info.chapters?.map(chapter => <option key={chapter.href} value={chapter.href}>{chapter.title}</option>)}
    </select><small>{text.epubNote}</small></label>}
    {loading && <p role="status">{text.loading}</p>}
    {error && <p className="textbookError" role="alert">{error}</p>}
    {!info && !loading && <p>{text.unavailable}</p>}
    <div className="textbookPages">{info?.format === "pdf" ? <canvas ref={canvas} aria-label={`${text.page} ${page}`}/>
      : <div className="textbookArticle" ref={article} dangerouslySetInnerHTML={{ __html: html }}/>}</div>
  </section>;
}
