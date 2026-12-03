// SPDX-License-Identifier: MPL-2.0
import { useEffect, useId, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import styles from "./ConversationView.module.css";

const MIN_INPUT_HEIGHT = 42;
const MAX_INPUT_HEIGHT = 120;
const clampInputHeight = (height: number) => Math.min(MAX_INPUT_HEIGHT, Math.max(MIN_INPUT_HEIGHT, height));

export interface ConversationMessage {
  role: "user" | "assistant";
  text: string;
  status?: string;
  error?: string;
  operation_id?: string;
  run_id?: string;
  truncated?: boolean;
}

export interface ConversationViewProps {
  title: string;
  messages: ConversationMessage[];
  busy: boolean;
  error?: string;
  onSend: (message: string) => void;
  onCancel?: () => void;
  toolbar?: ReactNode;
  actions?: ReactNode;
  compact?: boolean;
}

export function ConversationView({
  title, messages, busy, error, onSend, onCancel, toolbar, actions, compact = false,
}: ConversationViewProps) {
  const [draft, setDraft] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [inputHeight, setInputHeight] = useState<number>();
  const [initialInputHeight, setInitialInputHeight] = useState(MIN_INPUT_HEIGHT);
  const helpId = useId();
  const transcriptId = useId();
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const resizeDrag = useRef<{ id: number; startY: number; height: number } | null>(null);
  const empty = messages.length === 0;

  function readInputHeight() {
    return clampInputHeight(input.current?.getBoundingClientRect().height ?? MIN_INPUT_HEIGHT);
  }

  useEffect(() => { setInitialInputHeight(readInputHeight()); }, []);

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [messages, busy]);

  function send() {
    const message = draft.trim();
    if (!message || busy) return;
    onSend(message);
    setDraft("");
    if (compact) setExpanded(true);
  }

  function beginResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || resizeDrag.current) return;
    event.preventDefault();
    event.currentTarget.focus();
    resizeDrag.current = { id: event.pointerId, startY: event.clientY, height: readInputHeight() };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  }

  function moveResize(event: ReactPointerEvent<HTMLDivElement>) {
    const drag = resizeDrag.current;
    if (!drag || drag.id !== event.pointerId) return;
    setInputHeight(clampInputHeight(drag.height + drag.startY - event.clientY));
  }

  function endResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (resizeDrag.current?.id !== event.pointerId) return;
    resizeDrag.current = null;
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
  }

  return <section className={`${styles.conversation} ${empty ? styles.empty : ""} ${compact ? styles.compact : ""}`} aria-label="Conversation">
    <div id={transcriptId} className={empty ? styles.welcome : styles.body} hidden={compact && !expanded}>
      {!compact && <h1 className={empty ? styles.title : styles.visuallyHidden}>{title}</h1>}
      {!empty && <div className={styles.messages} role="log" aria-label="Conversation messages" aria-live="polite" aria-busy={busy}>
        {messages.map((message, index) => <article
          key={index}
          className={`${styles.message} ${message.role === "user" ? styles.user : styles.assistant}`}
          aria-label={`${message.role === "user" ? "You" : "Corinthos"} message`}
        >
          <div className={styles.messageHeading}>
            <strong>{message.role === "user" ? "You" : "Corinthos"}</strong>
            {message.status && <span className={styles.status}>{message.status}</span>}
          </div>
          <p className={styles.messageText}>{message.text}</p>
          {message.truncated && <p className={styles.notice}>Earlier output omitted from this view.</p>}
          {message.error && <p className={styles.messageError} role="alert">{message.error}</p>}
        </article>)}
        <div ref={end} />
      </div>}
    </div>
    <div className={styles.dock}>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {actions && <div className={styles.actions} aria-label="Run actions">{actions}</div>}
      {compact ? <header className={styles.compactToolbar} data-composer-toolbar>
        <div className={`${styles.toolbar} atlas-surface`}>{toolbar}</div>
        <h1 className="atlas-surface" title={title}>{title}</h1>
        <button className="atlas-surface" type="button" aria-expanded={expanded} aria-controls={transcriptId} onClick={()=>setExpanded(value=>!value)}>{expanded ? "Hide conversation" : "Show conversation"}</button>
      </header> : toolbar && <div className={styles.toolbar}>{toolbar}</div>}
      <form className={styles.composer} aria-label="Send a message" onSubmit={event => { event.preventDefault(); send(); }}>
        <label className={styles.visuallyHidden} htmlFor={`${helpId}-message`}>Message</label>
        <div className={styles.inputArea}>
          <textarea
            ref={input}
            id={`${helpId}-message`}
            aria-describedby={helpId}
            placeholder="Ask Corinthos…"
            value={draft}
            maxLength={4096}
            rows={2}
            style={{ height: inputHeight }}
            disabled={busy}
            onChange={event => setDraft(event.target.value)}
            onKeyDown={event => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                if (!event.repeat) send();
              }
            }}
          />
          <div className={styles.resizeHandle}
            role="separator" tabIndex={0} aria-label="Resize message input" aria-orientation="horizontal"
            aria-controls={`${helpId}-message`} aria-valuemin={MIN_INPUT_HEIGHT} aria-valuemax={MAX_INPUT_HEIGHT}
            aria-valuenow={Math.round(inputHeight ?? initialInputHeight)} aria-valuetext={`${Math.round(inputHeight ?? initialInputHeight)} pixels high`}
            onPointerDown={beginResize} onPointerMove={moveResize} onPointerUp={endResize} onPointerCancel={endResize} onLostPointerCapture={endResize}
            onKeyDown={event => {
              let height = readInputHeight();
              if (event.key === "ArrowUp") height += 8;
              else if (event.key === "ArrowDown") height -= 8;
              else if (event.key === "Home") height = MIN_INPUT_HEIGHT;
              else if (event.key === "End") height = MAX_INPUT_HEIGHT;
              else return;
              event.preventDefault();
              setInputHeight(clampInputHeight(height));
            }}
          />
        </div>
        <div className={styles.buttons}>
          {busy && onCancel && <button type="button" className={styles.cancel} onClick={onCancel}>Cancel</button>}
          <button type="submit" className={styles.send} disabled={busy || !draft.trim()}>Send</button>
        </div>
      </form>
      <div className={styles.composerNote}>
        <span id={helpId}>Enter to send · Shift+Enter for a new line</span>
        {busy && <span role="status">Corinthos is working…</span>}
      </div>
    </div>
  </section>;
}
