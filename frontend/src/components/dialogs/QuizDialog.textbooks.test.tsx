// @vitest-environment jsdom
import { act, createRef, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { QuizDialog } from "./QuizDialog";
import { APP_COPY_ZH_CN } from "../../lib/appCopy.zh-CN";
import type { Topic, TopicQuizSession } from "../../lib/types";

vi.mock("../textbooks/TextbookReader", () => ({ default: ({ reference, onClose }: any) => <div data-testid="reader">
  <span>{reference.book_title} · PDF {reference.pdf_page}</span><button onClick={onClose}>返回题目</button>
</div> }));
const ref = { id: "t-test", book_id: "medical", book_title: "医学统计学", section_title: "t 检验", pdf_page: 68 };
const topic = { id: "means", title: "均数比较", metadata: { study_references: [ref] } } as unknown as Topic;
const session = { session_id: "test", generator: "test", questions: [{ id: "q1", prompt: "请选择合适的方法", choices: ["甲", "乙", "丙", "丁"], explanation: "", topic_reference_fallback: false }] } as TopicQuizSession;
function Harness({ review = false, regenerate, advanced = false, switchMode }: { review?: boolean; regenerate?: () => Promise<void>; advanced?: boolean; switchMode?: (mode: "standard" | "advanced") => Promise<void> }) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const displayed = advanced ? { ...session, quiz_mode: "advanced" as const, questions: session.questions.map(q => ({ ...q,
    source: { kind: "adapted" as const, reference_id: ref.id, locator: "8.1.1 Example" }, skill: "calculation" as const, study_references: [ref] })) } : session;
  return <QuizDialog session={displayed} selectedTopic={topic} modalRef={createRef()} closeButtonRef={createRef()} closeModal={() => {}}
    error={null} reviews={review ? [{ question_id: "q1", prompt: "请选择合适的方法", was_correct: false,
      selected_choice: "甲", correct_choice: "乙", explanation: "根据是否配对选择", study_references: [ref], topic_reference_fallback: false }] : null}
    answers={answers} setAnswers={setAnswers} loading={false} submitQuiz={async () => {}} regenerateQuiz={regenerate} switchQuizMode={switchMode} copy={APP_COPY_ZH_CN}/>;
}
let root: Root;
let host: HTMLDivElement;
beforeEach(() => { vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true); host = document.createElement("div"); document.body.append(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); Reflect.deleteProperty(window, "clewDesktop"); vi.unstubAllGlobals(); });
it("opens the topic book for a cached question and returns without losing the selected answer", async () => {
  act(() => root.render(<Harness/>));
  act(() => host.querySelector<HTMLButtonElement>(".quizChoice")!.click());
  expect(host.querySelector('.quizChoice[aria-pressed="true"]')?.textContent).toBe("甲");
  expect(host.textContent).toContain("本主题教材");
  expect(host.querySelector("details")?.open).toBe(false);
  act(() => host.querySelector("summary")!.click());
  await act(async () => host.querySelector<HTMLButtonElement>(".studyReferenceButton")!.click());
  expect(host.querySelector('[data-testid="reader"]')?.textContent).toContain("PDF 68");
  act(() => Array.from(host.querySelectorAll("button")).find(button => button.textContent === "返回题目")!.click());
  expect(host.querySelector('[data-testid="reader"]')).toBeNull();
  expect(host.querySelector('.quizChoice[aria-pressed="true"]')?.textContent).toBe("甲");
});
it("opens the default reader with the bound book id and keeps the quiz compact", async () => {
  const openTextbook = vi.fn().mockResolvedValue({ excerpt: true, page_start: 68, page_end: 72 });
  window.clewDesktop = { openTextbook } as unknown as NonNullable<typeof window.clewDesktop>;
  act(() => root.render(<Harness/>));
  act(() => host.querySelector<HTMLButtonElement>(".quizChoice")!.click());
  act(() => host.querySelector("summary")!.click());
  await act(async () => host.querySelector<HTMLButtonElement>(".studyReferenceButton")!.click());
  expect(openTextbook).toHaveBeenCalledWith("medical", 68);
  expect(host.querySelector('[data-testid="reader"]')).toBeNull();
  expect(host.querySelector("details")?.open).toBe(false);
  expect(host.textContent).toContain("已从目标页打开教材选页 · PDF 68–72");
  expect(host.querySelector('.quizChoice[aria-pressed="true"]')?.textContent).toBe("甲");
});
it("shows the precise question reference next to an incorrect answer's explanation", () => {
  act(() => root.render(<Harness review/>));
  expect(host.textContent).toContain("根据是否配对选择");
  expect(host.textContent).toContain("本题知识点");
  expect(host.querySelector(".studyReferenceButton")?.textContent).toContain("t 检验");
});
it("requires an explicit confirmation before replacing saved questions", async () => {
  const regenerate = vi.fn().mockResolvedValue(undefined);
  act(() => root.render(<Harness regenerate={regenerate}/>));
  const button = (text: string) => Array.from(host.querySelectorAll("button")).find(item => item.textContent === text)!;
  act(() => button("重新出题").click());
  expect(regenerate).not.toHaveBeenCalled();
  act(() => button("保留原题").click());
  expect(regenerate).not.toHaveBeenCalled();
  act(() => button("重新出题").click());
  await act(async () => button("确认重新出题").click());
  expect(regenerate).toHaveBeenCalledOnce();
});

it("labels advanced adaptations and lets the learner return to the separate basic test", async () => {
  const switchMode = vi.fn().mockResolvedValue(undefined);
  act(() => root.render(<Harness advanced switchMode={switchMode}/>));
  expect(host.textContent).toContain("教材进阶练习");
  expect(host.textContent).toContain("不改变章节完成状态");
  expect(host.querySelector(".quizSource")?.textContent).toContain("计算应用 · 改编自 医学统计学 · 8.1.1 Example");
  expect(host.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.disabled).toBe(true);
  await act(async () => Array.from(host.querySelectorAll("button")).find(button => button.textContent === "基础测验")!.click());
  expect(switchMode).toHaveBeenCalledWith("standard");
});
