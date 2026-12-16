import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API = import.meta.env.VITE_API_BASE_URL || "";
const GREETING =
  "Hi, I’m Chatvocate. Ask about a section or a term in the IPC and I’ll look it up for you.";
const STARTERS = ["What is Section 302?", "Explain the right of private defence", "What does theft mean in the IPC?"];

function makeSessionId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function readSessionId() {
  let id = localStorage.getItem("chatvocate-session");
  if (!id) {
    id = makeSessionId();
    localStorage.setItem("chatvocate-session", id);
  }
  return id;
}

function normalizeMessage(message, fallbackId) {
  if (!message || !["user", "assistant"].includes(message.role) || typeof message.content !== "string") {
    return null;
  }
  const sources = Array.isArray(message.sources)
    ? message.sources.filter((source) => source && typeof source.number === "string")
    : [];
  return { ...message, id: message.id ?? fallbackId, sources };
}

function Icon({ name, size = 18 }) {
  const shared = { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true };
  const paths = {
    sparkle: <><path d="m12 3 1.4 5.2L19 10l-5.6 1.8L12 17l-1.4-5.2L5 10l5.6-1.8L12 3Z"/><path d="m19 15 .7 2.3L22 18l-2.3.7L19 21l-.7-2.3L16 18l2.3-.7L19 15Z"/></>,
    book: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5v-16Z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20M8 7h8M8 10h7"/></>,
    info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></>,
    send: <><path d="m21 3-7.2 18-3.7-7.1L3 10.2 21 3Z"/><path d="M10.1 13.9 21 3"/></>,
    add: <path d="M12 5v14M5 12h14"/>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16"/></>,
    trash: <><path d="M4 7h16M10 11v6M14 11v6M6 7l1 14h10l1-14M9 7V4h6v3"/></>,
    x: <><path d="m18 6-12 12M6 6l12 12"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    shield: <><path d="M12 3 20 6v5c0 5-3.4 8.4-8 10-4.6-1.6-8-5-8-10V6l8-3Z"/><path d="m9 12 2 2 4-4"/></>,
    search: <><circle cx="10.8" cy="10.8" r="6.3"/><path d="m16 16 4.5 4.5"/></>,
  };
  return <svg {...shared}>{paths[name]}</svg>;
}

function AppMark({ small = false }) {
  return <span className={`app-mark ${small ? "app-mark-small" : ""}`}><Icon name="book" size={small ? 16 : 19} /></span>;
}

function SourceList({ sources = [] }) {
  if (!sources.length) return null;
  return (
    <div className="source-list" aria-label="Source passages">
      <div className="source-label">PDF source</div>
      <div className="source-chips">
        {sources.map((source) => (
          <a
            className="source-chip"
            href={`${API}/media/ipc.pdf#page=${source.pdf_page || source.page + 14}`}
            target="_blank"
            rel="noreferrer"
            key={`${source.number}-${source.pdf_page}`}
            title={`Open the source PDF at page ${source.pdf_page || source.page + 14}`}
          >
            <Icon name="book" size={14} />
            <span>Section {source.number}</span>
            <span className="source-dot">·</span>
            <span>p. {source.page}</span>
            <Icon name="arrow" size={13} />
          </a>
        ))}
      </div>
    </div>
  );
}

function Message({ message }) {
  const user = message.role === "user";
  return (
    <article className={`message-row ${user ? "message-user" : "message-assistant"}`}>
      {!user && <AppMark small />}
      <div className="message-content-wrap">
        {!user && <div className="speaker-label">Chatvocate</div>}
        <div className={`message-bubble ${user ? "user-bubble" : "assistant-bubble"}`}>{message.content}</div>
        {!user && <SourceList sources={message.sources} />}
      </div>
    </article>
  );
}

function Modal({ title, icon, onClose, children, wide = false }) {
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className={`modal-card ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-header">
          <div className="modal-title"><AppMark small /><span>{title}</span></div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
        </header>
        {children}
      </section>
    </div>
  );
}

function SectionsDialog({ onClose, onChoose }) {
  const [query, setQuery] = useState("");
  const [sections, setSections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const response = await fetch(`${API}/api/sections/?q=${encodeURIComponent(query)}`);
        if (!response.ok) throw new Error("Couldn't load the IPC section list.");
        const data = await response.json();
        if (live) { setSections(data.sections || []); setError(""); }
      } catch (err) {
        if (live) setError(err.message || "The API is unavailable.");
      } finally {
        if (live) setLoading(false);
      }
    }, 180);
    return () => { live = false; window.clearTimeout(timer); };
  }, [query]);

  return (
    <Modal title="IPC sections" onClose={onClose} wide>
      <div className="sections-search"><Icon name="search" size={18} /><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search a section number or topic..." /></div>
      <div className="section-results">
        {loading && <div className="dialog-hint">Searching the local IPC index…</div>}
        {!loading && error && <div className="dialog-hint error-hint">{error}</div>}
        {!loading && !error && sections.length === 0 && <div className="dialog-hint">No matching sections. Try another number or topic.</div>}
        {!loading && sections.map((section) => (
          <button className="section-result" key={section.number} onClick={() => onChoose(section.number)}>
            <span className="section-number">{section.number}</span>
            <span className="section-result-main"><strong>{section.title}</strong><small>{section.chapter || "Indian Penal Code"} · source page {section.page}</small></span>
            <Icon name="arrow" size={17} />
          </button>
        ))}
      </div>
      <footer className="sections-footer">Choose a section to ask Chatvocate about its text.</footer>
    </Modal>
  );
}

function App() {
  const [sessionId, setSessionId] = useState(readSessionId);
  const [messages, setMessages] = useState([{ id: "greeting", role: "assistant", content: GREETING, sources: [] }]);
  const [input, setInput] = useState("");
  const [pending, setPending] = useState(false);
  const [apiDown, setApiDown] = useState(false);
  const [showSections, setShowSections] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const scrollRef = useRef(null);
  const inputRef = useRef(null);
  const hasConversation = messages.some((message) => message.role === "user");

  useEffect(() => {
    let live = true;
    fetch(`${API}/api/sessions/${encodeURIComponent(sessionId)}/`)
      .then((response) => response.ok ? response.json() : Promise.reject(new Error("API unavailable")))
      .then((data) => {
        if (data?.session_id !== sessionId || !Array.isArray(data.messages)) {
          throw new Error("Unexpected response from the chat API.");
        }
        const history = data.messages
          .map((message, index) => normalizeMessage(message, `history-${index}`))
          .filter(Boolean);
        if (live && history.length) setMessages(history);
        if (live) setApiDown(false);
      })
      .catch(() => { if (live) setApiDown(true); });
    return () => { live = false; };
  }, [sessionId]);

  // The backend can take a moment to start after Vite. Keep checking so the
  // offline banner clears as soon as Django becomes reachable.
  useEffect(() => {
    if (!apiDown) return undefined;
    let live = true;
    const checkApi = async () => {
      try {
        const response = await fetch(`${API}/api/health/`, { cache: "no-store" });
        if (!response.ok) return;
        const data = await response.json();
        if (live && data?.name === "Chatvocate" && data?.status === "ok") setApiDown(false);
      } catch {
        // Keep retrying while the local backend starts.
      }
    };
    checkApi();
    const interval = window.setInterval(checkApi, 2000);
    return () => {
      live = false;
      window.clearInterval(interval);
    };
  }, [apiDown]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, pending]);

  async function sendMessage(value = input) {
    const question = value.trim();
    if (!question || pending) return;
    setInput("");
    setApiDown(false);
    setMessages((current) => [...current, { id: `user-${Date.now()}`, role: "user", content: question, sources: [] }]);
    setPending(true);
    try {
      const response = await fetch(`${API}/api/chat/`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sessionId, message: question }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(data?.detail || `The request failed (${response.status}).`);
      }
      const reply = normalizeMessage(data?.message, `assistant-${Date.now()}`);
      if (!reply) {
        throw new Error("Chatvocate received an unexpected API response. Check that its Django server is running on port 8000.");
      }
      setMessages((current) => [...current, reply]);
    } catch (error) {
      const connectionError = error instanceof TypeError;
      setApiDown(connectionError);
      setMessages((current) => [...current, {
        id: `error-${Date.now()}`,
        role: "assistant",
        content: connectionError
          ? `${error.message || "Chatvocate couldn't reach the API."} Make sure the Django server is running, then try again.`
          : (error.message || "Chatvocate could not process that request."),
        sources: [],
      }]);
    } finally {
      setPending(false);
      inputRef.current?.focus();
    }
  }

  async function startNewChat() {
    try { await fetch(`${API}/api/sessions/${encodeURIComponent(sessionId)}/`, { method: "DELETE" }); } catch { /* The new local session still works when the API returns. */ }
    const next = makeSessionId();
    localStorage.setItem("chatvocate-session", next);
    setMessages([{ id: "greeting", role: "assistant", content: GREETING, sources: [] }]);
    setSessionId(next);
    setInput("");
    setApiDown(false);
    setSidebarOpen(false);
    inputRef.current?.focus();
  }

  function askSection(number) {
    setShowSections(false);
    setSidebarOpen(false);
    sendMessage(`Explain Section ${number}`);
  }

  function openSections() {
    setShowSections(true);
    setSidebarOpen(false);
  }

  return (
    <div className="app-shell">
      <button
        className={`sidebar-backdrop ${sidebarOpen ? "is-visible" : ""}`}
        aria-label="Close navigation"
        tabIndex={sidebarOpen ? 0 : -1}
        onClick={() => setSidebarOpen(false)}
      />

      <aside className={`app-sidebar ${sidebarOpen ? "sidebar-open" : ""}`} aria-label="Main navigation">
        <div className="sidebar-top">
          <a className="brand" href="#top" aria-label="Chatvocate home">
            <AppMark />
            <span><strong>Chatvocate</strong><small>IPC PDF assistant</small></span>
          </a>
          <button className="icon-button sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="Close navigation">
            <Icon name="x" size={19} />
          </button>
        </div>

        <button className="sidebar-new-chat" onClick={startNewChat}>
          <Icon name="add" size={18} />
          <span>New chat</span>
        </button>

        <nav className="sidebar-nav" aria-label="Workspace">
          <div className="sidebar-label">Workspace</div>
          <button className="sidebar-nav-item is-active" onClick={openSections}>
            <Icon name="book" size={18} />
            <span>IPC sections</span>
            <Icon name="arrow" size={15} />
          </button>
          <div className="sidebar-divider" />
          <div className="sidebar-label">Current assistant</div>
          <div className="sidebar-context">
            <span className="sidebar-context-mark"><Icon name="shield" size={17} /></span>
            <span><strong>Chatvocate</strong><small>Answers from the supplied PDF</small></span>
          </div>
        </nav>

        <div className="sidebar-bottom">
          <span className="sidebar-bottom-mark"><Icon name="book" size={15} /></span>
          <span>Indian Penal Code reference</span>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left">
            <button className="mobile-menu icon-button" onClick={() => setSidebarOpen(true)} aria-label="Open navigation">
              <Icon name="menu" size={20} />
            </button>
            <div className="topbar-heading">
              <span className="topbar-eyebrow">DOCUMENT WORKSPACE</span>
              <strong>Indian Penal Code</strong>
            </div>
          </div>
          <div className="topbar-right">
            <button className="topbar-action sections-action" onClick={openSections}>
              <Icon name="book" size={17} /><span>IPC sections</span>
            </button>
            <button className="topbar-action clear-action" onClick={startNewChat}>
              <Icon name="trash" size={16} /><span>Clear chat</span>
            </button>
          </div>
        </header>

        <main id="top" className={`workspace ${hasConversation ? "workspace-chatting" : "workspace-welcome"}`}>
          {apiDown && (
            <div className="api-notice" role="status">
              <span className="api-dot" />
              <span>The chat API is offline. Start Django at <code>127.0.0.1:8000</code> to search the document.</span>
            </div>
          )}

          {!hasConversation ? (
            <section className="welcome-panel" aria-label="Start a conversation">
              <div className="welcome-heading">
                <div className="welcome-kicker"><span /> GROUNDED IN YOUR DOCUMENT</div>
                <h1>All your IPC essentials, at your fingertips<br /><em></em></h1>
                <p>Ask about a section or a phrase. Chatvocate will look for the answer in the document you supplied.</p>
              </div>

              <div className="welcome-greeting">
                <AppMark small />
                <p>{GREETING}</p>
              </div>

              <div className="suggestion-area">
                <div className="suggestion-heading">
                  <h2>Start with a question</h2>
                  <span>Suggested prompts</span>
                </div>
                <div className="starter-prompts">
                  {STARTERS.map((prompt, index) => (
                    <button className="starter-card" key={prompt} onClick={() => sendMessage(prompt)}>
                      <span className="starter-card-icon"><Icon name={["book", "shield", "search"][index]} size={18} /></span>
                      <span className="starter-card-text">{prompt}</span>
                      <Icon name="arrow" size={16} />
                    </button>
                  ))}
                </div>
              </div>
            </section>
          ) : (
            <section className="chat-stage" aria-label="Chat with Chatvocate">
              <div className="conversation" ref={scrollRef}>
                {messages.map((message) => <Message message={message} key={message.id} />)}
                {pending && (
                  <div className="message-row message-assistant">
                    <AppMark small />
                    <div className="typing-indicator"><i /><i /><i /><span>Searching the IPC text…</span></div>
                  </div>
                )}
              </div>
            </section>
          )}

          <div className="composer-area">
            <form className="composer" onSubmit={(event) => { event.preventDefault(); sendMessage(); }}>
              <textarea
                ref={inputRef}
                rows="1"
                value={input}
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); sendMessage(); } }}
                placeholder="Ask about a section or term in the IPC PDF…"
                aria-label="Your question"
                disabled={pending}
              />
              <button className="send-button" aria-label="Send message" type="submit" disabled={!input.trim() || pending}>
                <Icon name="send" size={18} />
              </button>
            </form>
            <div className="composer-footnote">
              <span><Icon name="shield" size={13} /> Answers use the supplied PDF</span>
              <span>Enter to send <i /> Shift + Enter for a new line</span>
            </div>
          </div>
        </main>

        <footer className="page-footer">
          <span>Chatvocate</span><i />A document-based IPC reference assistant<i /><span>Source: supplied PDF</span>
        </footer>
      </div>

      {showSections && <SectionsDialog onClose={() => setShowSections(false)} onChoose={askSection} />}
    </div>
  );
}

class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    console.error("Chatvocate display error:", error);
  }

  render() {
    if (this.state.failed) {
      return (
        <main className="fatal-error">
          <section>
            <h1>Chatvocate hit a display error.</h1>
            <p>Your chat is saved. Reload the page to continue.</p>
            <button onClick={() => window.location.reload()}>Reload Chatvocate</button>
          </section>
        </main>
      );
    }
    return this.props.children;
  }
}

createRoot(document.getElementById("root")).render(<AppErrorBoundary><App /></AppErrorBoundary>);
