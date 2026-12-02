// SPDX-License-Identifier: MPL-2.0
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, expect, it, vi } from "vitest";
import { ConversationView, type ConversationViewProps } from "./ConversationView";

const mounted: { root: Root; host: HTMLDivElement }[] = [];
const environment = globalThis as typeof globalThis & { IS_REACT_ACT_ENVIRONMENT: boolean };

async function render(props: Partial<ConversationViewProps> = {}) {
  environment.IS_REACT_ACT_ENVIRONMENT = true;
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  mounted.push({ root, host });
  const onSend = props.onSend ?? vi.fn();
  await act(async () => root.render(<ConversationView
    title="Main Corinthos chat" messages={[]} busy={false} {...props} onSend={onSend}
  />));
  return { host, root, onSend };
}

async function input(host: HTMLDivElement, value: string) {
  const textarea = host.querySelector("textarea")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")!.set!.call(textarea, value);
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
  });
  return textarea;
}

function pointer(target: Element, type: string, y: number, pointerId = 1, button = 0) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientY: y, button });
  Object.defineProperty(event, "pointerId", { value: pointerId });
  target.dispatchEvent(event);
}

function resizeInput(host: HTMLDivElement, initialHeight = 58) {
  const textarea = host.querySelector("textarea")!;
  const handle = host.querySelector<HTMLDivElement>('[role="separator"][aria-label="Resize message input"]')!;
  vi.spyOn(textarea, "getBoundingClientRect").mockImplementation(() => ({
    height: Number.parseFloat(textarea.style.height) || initialHeight,
  } as DOMRect));
  let captured: number | null = null;
  handle.setPointerCapture = vi.fn(id => { captured = id; });
  handle.hasPointerCapture = id => captured === id;
  handle.releasePointerCapture = vi.fn(() => { captured = null; });
  return { textarea, handle };
}

afterEach(async () => {
  for (const { root, host } of mounted.splice(0)) {
    await act(async () => root.unmount());
    host.remove();
  }
  environment.IS_REACT_ACT_ENVIRONMENT = false;
});

it("shows the provided title and an accessible usable composer with caller controls", async () => {
  const { host, onSend } = await render({
    toolbar: <label>Provider<select aria-label="Provider"><option>Local provider</option></select></label>,
    actions: <button type="button">Apply Changes to Project A</button>,
  });
  expect(host.querySelector("h1")!.textContent).toBe("Main Corinthos chat");
  expect(host.querySelector("label[for]")!.textContent).toBe("Message");
  expect(host.querySelector("textarea")!.placeholder).toBe("Ask Corinthos…");
  expect(host.querySelector("textarea")!.maxLength).toBe(4096);
  expect(host.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  expect(host.querySelector('select[aria-label="Provider"]')).not.toBeNull();
  expect(host.textContent).toContain("Apply Changes to Project A");
  await input(host, "  Hello Corinthos  ");
  await act(async () => host.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
  expect(onSend).toHaveBeenCalledExactlyOnceWith("Hello Corinthos");
  expect(host.querySelector("textarea")!.value).toBe("");
});

it("keeps compact chat docked with a collapsible transcript and expands after sending", async () => {
  const { host, onSend } = await render({compact:true,toolbar:<span>Codex</span>,messages:[{role:"assistant",text:"Retained project answer"}]});
  const toggle=Array.from(host.querySelectorAll("button")).find(node=>node.textContent==="Show conversation")!;
  const transcript=host.querySelector<HTMLElement>(`#${CSS.escape(toggle.getAttribute("aria-controls")!)}`)!;
  expect(host.querySelectorAll("h1")).toHaveLength(1);
  expect(toggle.closest("header")?.textContent).toBe("CodexMain Corinthos chatShow conversation");
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  expect(transcript.hidden).toBe(true);
  await act(async()=>toggle.click());
  expect(transcript.hidden).toBe(false);
  expect(host.textContent).toContain("Retained project answer");
  await act(async()=>toggle.click());
  await input(host,"New message");
  await act(async()=>host.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
  expect(onSend).toHaveBeenCalledExactlyOnceWith("New message");
  expect(transcript.hidden).toBe(false);
});

it("sends with Enter while preserving Shift+Enter and IME composition", async () => {
  const { host, onSend } = await render();
  const textarea = await input(host, "A message\nwith a second line");
  const newline = new KeyboardEvent("keydown", { key: "Enter", shiftKey: true, bubbles: true, cancelable: true });
  const composing = new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true, cancelable: true });
  const repeated = new KeyboardEvent("keydown", { key: "Enter", repeat: true, bubbles: true, cancelable: true });
  await act(async () => {
    textarea.dispatchEvent(newline);
    textarea.dispatchEvent(composing);
    textarea.dispatchEvent(repeated);
  });
  expect(onSend).not.toHaveBeenCalled();
  expect(newline.defaultPrevented).toBe(false);
  expect(composing.defaultPrevented).toBe(false);
  expect(repeated.defaultPrevented).toBe(true);
  const send = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
  await act(async () => textarea.dispatchEvent(send));
  expect(send.defaultPrevented).toBe(true);
  expect(onSend).toHaveBeenCalledExactlyOnceWith("A message\nwith a second line");
});

it("keeps the initial two-row size, then grows upward and shrinks downward from the resize grip", async () => {
  const { host, onSend } = await render({ compact: true });
  const { textarea, handle } = resizeInput(host);
  expect(textarea.rows).toBe(2);
  expect(textarea.style.height).toBe("");
  await input(host, "Draft retained while resizing");
  await act(async () => {
    pointer(handle, "pointerdown", 200);
    pointer(handle, "pointermove", 165);
  });
  expect(handle.setPointerCapture).toHaveBeenCalledExactlyOnceWith(1);
  expect(document.activeElement).toBe(handle);
  expect(textarea.style.height).toBe("93px");
  expect(handle.getAttribute("aria-valuenow")).toBe("93");
  await act(async () => {
    pointer(handle, "pointerup", 165);
    pointer(handle, "pointerdown", 165);
    pointer(handle, "pointermove", 185);
    pointer(handle, "pointerup", 185);
    pointer(handle, "pointermove", 100);
  });
  expect(textarea.style.height).toBe("73px");
  expect(textarea.value).toBe("Draft retained while resizing");
  expect(onSend).not.toHaveBeenCalled();
  expect(host.querySelector('[aria-expanded="false"]')).not.toBeNull();
});

it("bounds pointer resizing and ignores other pointers and non-left mouse buttons", async () => {
  const { host } = await render();
  const { textarea, handle } = resizeInput(host);
  await act(async () => {
    pointer(handle, "pointerdown", 200, 1, 2);
    pointer(handle, "pointermove", 100);
  });
  expect(textarea.style.height).toBe("");
  await act(async () => {
    pointer(handle, "pointerdown", 200);
    pointer(handle, "pointermove", 100, 2);
  });
  expect(textarea.style.height).toBe("");
  await act(async () => pointer(handle, "pointermove", -1000));
  expect(textarea.style.height).toBe("120px");
  await act(async () => pointer(handle, "pointermove", 1000));
  expect(textarea.style.height).toBe("42px");
  expect(handle.getAttribute("aria-valuenow")).toBe("42");
});

it.each(["pointerup", "pointercancel", "lostpointercapture"])("stops resizing after %s and permits another drag", async type => {
  const { host } = await render();
  const { textarea, handle } = resizeInput(host);
  await act(async () => {
    pointer(handle, "pointerdown", 200);
    pointer(handle, "pointermove", 180);
    pointer(handle, type, 180, 2);
    pointer(handle, "pointermove", 170);
  });
  expect(textarea.style.height).toBe("88px");
  await act(async () => {
    pointer(handle, type, 170);
    pointer(handle, "pointermove", 130);
  });
  expect(textarea.style.height).toBe("88px");
  expect(handle.releasePointerCapture).toHaveBeenCalledExactlyOnceWith(1);
  await act(async () => {
    pointer(handle, "pointerdown", 170);
    pointer(handle, "pointermove", 180);
  });
  expect(textarea.style.height).toBe("78px");
});

it("resizes with focused arrow keys, Home and End without sending or changing the transcript", async () => {
  const { host, onSend } = await render({ compact: true });
  const { textarea, handle } = resizeInput(host);
  expect(handle.tabIndex).toBe(0);
  expect(handle.getAttribute("aria-orientation")).toBe("horizontal");
  expect(handle.getAttribute("aria-controls")).toBe(textarea.id);
  expect(handle.getAttribute("aria-valuemin")).toBe("42");
  expect(handle.getAttribute("aria-valuemax")).toBe("120");
  const key = async (value: string) => {
    const event = new KeyboardEvent("keydown", { key: value, bubbles: true, cancelable: true });
    await act(async () => handle.dispatchEvent(event));
    return event;
  };
  handle.focus();
  await input(host, "Retained draft");
  expect((await key("ArrowUp")).defaultPrevented).toBe(true);
  expect(textarea.style.height).toBe("66px");
  await key("ArrowDown");
  expect(textarea.style.height).toBe("58px");
  await key("End");
  await key("ArrowUp");
  expect(textarea.style.height).toBe("120px");
  await key("Home");
  await key("ArrowDown");
  expect(textarea.style.height).toBe("42px");
  expect(handle.getAttribute("aria-valuetext")).toBe("42 pixels high");
  expect((await key("Enter")).defaultPrevented).toBe(false);
  expect(onSend).not.toHaveBeenCalled();
  expect(textarea.value).toBe("Retained draft");
  expect(host.querySelector('[aria-expanded="false"]')).not.toBeNull();
});

it("keeps busy cancellation and provider failures visible without sending again", async () => {
  const cancel = vi.fn();
  const { host, onSend } = await render({ busy: true, onCancel: cancel, error: "Provider unavailable" });
  expect(host.querySelector("textarea")!.disabled).toBe(true);
  expect(host.querySelector('[role="status"]')!.textContent).toBe("Corinthos is working…");
  expect(host.querySelector('[role="alert"]')!.textContent).toBe("Provider unavailable");
  const button = Array.from(host.querySelectorAll("button")).find(item => item.textContent === "Cancel")!;
  await act(async () => button.click());
  expect(cancel).toHaveBeenCalledOnce();
  expect(onSend).not.toHaveBeenCalled();
});

it("renders message text safely with role, status, error and truncation observations", async () => {
  const { host } = await render({
    title: '"Atlas" project chat',
    messages: [
      { role: "user", text: "Inspect <script>unsafe()</script>" },
      { role: "assistant", text: "Observed response\nSecond line", status: "FAILED", error: "Process stopped", truncated: true },
    ],
  });
  expect(host.querySelector('[role="log"]')).not.toBeNull();
  expect(host.querySelectorAll("article")).toHaveLength(2);
  expect(host.querySelector("script")).toBeNull();
  expect(host.textContent).toContain("Inspect <script>unsafe()</script>");
  expect(host.textContent).toContain("Observed response\nSecond line");
  expect(host.textContent).toContain("Earlier output omitted from this view.");
  expect(host.querySelector('[role="alert"]')!.textContent).toBe("Process stopped");
  expect(host.textContent).toContain("FAILED");
  expect(host.textContent).not.toContain("Applied");
});
