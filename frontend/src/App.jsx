import { useEffect, useRef, useState } from 'react';
import { messageReferences, pdfHref } from './references.js';

const STATUS = { queued: 'Queued', indexing: 'Indexing', ready: 'Indexed', failed: 'Failed' };
const EXAMPLES = [
  ['Milestones', 'What are the key milestones and deadlines?'],
  ['Requirements', 'What requirements and acceptance criteria are listed?'],
  ['Risks', 'What risks or dependencies are documented?'],
];

async function api(path, options) {
  const response = await fetch('/api' + path, options);
  if (response.status === 204) return;
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof payload?.detail === 'string' ? payload.detail : 'The request could not be completed.';
    throw new Error(detail);
  }
  return payload;
}

function DocumentItem({ document, onRetry, onRemove, busy }) {
  const status = STATUS[document.status];
  return (
    <li className="document">
      <div className="document-top">
        <span className="pdf-mark" aria-hidden="true">PDF</span>
        <a href={pdfHref(document.id)} target="_blank" rel="noreferrer" title={document.filename}>
          {document.filename}
        </a>
      </div>
      <div className="document-details">
        <span className={'doc-status ' + document.status}><i />{status}</span>
        {document.page_count && <span>{document.page_count} {document.page_count === 1 ? 'page' : 'pages'}</span>}
      </div>
      {document.error && <p className="doc-error">{document.error}</p>}
      <div className="document-actions">
        {document.status === 'failed' && (
          <button type="button" disabled={busy} onClick={() => onRetry(document.id)}>Retry</button>
        )}
        <button type="button" disabled={busy} onClick={() => onRemove(document)}>Remove</button>
      </div>
    </li>
  );
}

function ChatMessage({ message }) {
  const { title, items: sources } = messageReferences(message);
  return (
    <article className={'message ' + message.kind}>
      <div className="message-name">{message.kind === 'question' ? 'You' : 'InfraIntel AI'}</div>
      <p className="message-body">{message.text}</p>
      {sources?.length > 0 && (
        <section aria-label={title} className="citations">
          <h3>{title}</h3>
          {sources.map((source) => (
            <a key={source.number} className="citation" target="_blank" rel="noreferrer"
              href={pdfHref(source.document_id, source.page)}>
              <span className="citation-number">{source.number}</span>
              <span className="min-w-0">
                <strong>{source.filename} · Page {source.page}</strong>
                <span className="citation-excerpt">{source.excerpt}</span>
              </span>
            </a>
          ))}
        </section>
      )}
    </article>
  );
}

export default function App() {
  const [documents, setDocuments] = useState([]);
  const [connection, setConnection] = useState('Connecting');
  const [scope, setScope] = useState('');
  const [fileError, setFileError] = useState('');
  const [uploading, setUploading] = useState(false);
  const [busyDocument, setBusyDocument] = useState('');
  const [question, setQuestion] = useState('');
  const [messages, setMessages] = useState([]);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState('');
  const input = useRef(null);
  const questionInput = useRef(null);
  const messagesEnd = useRef(null);
  const refreshId = useRef(0);

  async function refresh() {
    const id = ++refreshId.current;
    try {
      const list = await api('/documents');
      if (refreshId.current !== id) return;
      setDocuments(list);
      setConnection('Connected');
      setScope((current) => list.some((item) => item.id === current && item.status === 'ready') ? current : '');
    } catch {
      if (refreshId.current === id) setConnection('Disconnected');
    }
  }

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 3000);
    return () => {
      window.clearInterval(timer);
      refreshId.current += 1;
    };
  }, []);

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }, [messages, asking]);

  const ready = documents.filter((document) => document.status === 'ready');
  const pending = documents.filter((document) => ['queued', 'indexing'].includes(document.status)).length;
  const canAsk = ready.length > 0 && connection === 'Connected' && !asking;
  const promptNote = pending
    ? 'Indexing in progress. Your PDFs will be available here when ready.'
    : 'Upload a PDF to make it available for questions.';

  async function uploadFiles(event) {
    const files = Array.from(event.target.files);
    event.target.value = '';
    if (!files.length) return;
    setFileError('');
    setUploading(true);
    const failures = [];
    try {
      for (const file of files) {
        const form = new FormData();
        form.set('file', file);
        try {
          await api('/documents', { method: 'POST', body: form });
        } catch (error) {
          failures.push(file.name + ' · ' + error.message);
        }
      }
      if (failures.length) setFileError(failures.join('\n'));
      await refresh();
    } finally {
      setUploading(false);
    }
  }

  async function changeDocument(id, path, method) {
    setBusyDocument(id);
    setFileError('');
    try {
      await api('/documents/' + id + path, { method });
      await refresh();
    } catch (error) {
      setFileError(error.message);
    } finally {
      setBusyDocument('');
    }
  }

  function removeDocument(document) {
    if (window.confirm('Remove "' + document.filename + '" and its index?')) {
      changeDocument(document.id, '', 'DELETE');
    }
  }

  async function ask(event) {
    event.preventDefault();
    const text = question.trim();
    if (!canAsk || text.length < 2) return;
    setAsking(true);
    setAskError('');
    setQuestion('');
    const id = crypto.randomUUID();
    setMessages((previous) => [...previous, { id, kind: 'question', text }]);
    try {
      const answer = await api('/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: text, document_id: scope || null }),
      });
      setMessages((previous) => [...previous, { id: id + '-reply', kind: 'answer', text: answer.answer, citations: answer.citations, closestPassages: answer.closest_passages }]);
    } catch (error) {
      setAskError(error.message);
      setQuestion(text);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="workspace">
      <aside className="library">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          <div>InfraIntel <span>AI</span><small>Project document assistant</small></div>
        </div>

        <section className="library-content" aria-labelledby="library-title">
          <div className="library-heading">
            <h2 id="library-title">Document library</h2>
            <span>{documents.length}</span>
          </div>
          <input type="file" accept=".pdf,application/pdf" multiple ref={input} onChange={uploadFiles} hidden />
          <button className="upload" type="button" onClick={() => input.current?.click()}
            disabled={uploading || connection !== 'Connected'}>
            <span aria-hidden="true">+</span>{uploading ? 'Uploading…' : 'Upload PDF'}
          </button>
          <p className="file-limit">PDF · Up to 12 MB and 150 pages per file</p>
          {fileError && <p className="library-alert" role="alert">{fileError}</p>}
          {documents.length > 0 ? (
            <ul className="document-list">
              {documents.map((document) => (
                <DocumentItem key={document.id} document={document} busy={busyDocument === document.id}
                  onRetry={(id) => changeDocument(id, '/retry', 'POST')} onRemove={removeDocument} />
              ))}
            </ul>
          ) : (
            <div className="library-empty">
              <span className="empty-file" aria-hidden="true" />
              <p>No PDFs uploaded</p>
              <span>Files you add appear here.</span>
            </div>
          )}
        </section>

        <div className="library-footer">
          <span className={'connection-dot ' + connection.toLowerCase()} aria-hidden="true" />
          <span role="status">{connection}</span>
          <span className="ml-auto">Local workspace</span>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <span>Workspace</span>
          <label className="scope">
            <span>Search in</span>
            <span className="scope-select">
              <select value={scope} onChange={(event) => setScope(event.target.value)} aria-label="Search in">
                <option value="">All indexed PDFs</option>
                {ready.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}
              </select>
            </span>
          </label>
        </header>

        <div className="conversation">
          {messages.length ? (
            <div className="thread" aria-live="polite">
              {messages.map((message) => <ChatMessage key={message.id} message={message} />)}
              {asking && <p className="working" role="status">Searching your PDFs and preparing an answer…</p>}
              <div ref={messagesEnd} />
            </div>
          ) : (
            <section className="welcome">
              <div className="welcome-copy">
                <span className="section-label">Document Q&amp;A</span>
                <h1>Ask your project documents.</h1>
                <p>Find milestones, requirements, and risks with answers linked to the original PDF pages.</p>
              </div>
              <div className="welcome-motif" aria-hidden="true"><i /><i /><i /></div>
            </section>
          )}

          {!messages.length && (
            <div className="examples" aria-label="Example questions">
              {EXAMPLES.map(([label, text]) => (
                <button type="button" key={label} onClick={() => {
                  setQuestion(text);
                  questionInput.current?.focus();
                }}>{label}</button>
              ))}
            </div>
          )}
        </div>

        <div className="composer-dock">
          {connection === 'Disconnected' && <p className="notice" role="alert">Workspace connection lost. Retrying automatically.</p>}
          {askError && <p className="notice" role="alert">{askError}</p>}
          <form className="composer" onSubmit={ask}>
            <label htmlFor="question">Your question</label>
            <textarea ref={questionInput} id="question" placeholder="Ask a question about your project…"
              value={question} maxLength={1000} rows={2} onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  if (canAsk) event.currentTarget.form?.requestSubmit();
                }
              }} />
            <div className="composer-bottom">
              <span>{ready.length > 0 ? ready.length + (ready.length === 1 ? ' PDF indexed' : ' PDFs indexed') : promptNote}</span>
              <button className="send" type="submit" disabled={!canAsk || question.trim().length < 2}>
                {asking ? 'Asking…' : 'Ask'}
              </button>
            </div>
          </form>
        </div>
      </main>
    </div>
  );
}

