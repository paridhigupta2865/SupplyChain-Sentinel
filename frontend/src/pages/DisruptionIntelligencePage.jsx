import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Check,
  FileText,
  MessageSquare,
  Pencil,
  Plus,
  Send,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useApi } from '../hooks/useApi';
import { api } from '../services/endpoints';
import FactVsModelBanner from '../components/FactVsModelBanner';
import { ErrorBanner } from '../components/StateViews';

const MARKDOWN_COMPONENTS = {
  h1: ({ children }) => <h1 className="mt-4 mb-2 text-lg font-bold text-slate-900">{children}</h1>,
  h2: ({ children }) => <h2 className="mt-4 mb-2 text-base font-semibold text-slate-900">{children}</h2>,
  h3: ({ children }) => <h3 className="mt-3 mb-1.5 text-sm font-semibold text-slate-900">{children}</h3>,
  p: ({ children }) => <p className="mb-2.5 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="mb-2.5 ml-5 list-disc space-y-1">{children}</ul>,
  ol: ({ children }) => <ol className="mb-2.5 ml-5 list-decimal space-y-1">{children}</ol>,
  strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
  hr: () => <hr className="my-3 border-slate-200" />,
};

export default function DisruptionIntelligencePage() {
  const [searchParams] = useSearchParams();
  const initialSupplierId = searchParams.get('supplierId') || '';

  // Sidebar state ("chats" | "docs")
  const [sidebarTab, setSidebarTab] = useState('chats');
  const [conversations, setConversations] = useState([]);
  const [activeConvId, setActiveConvId] = useState(null);
  const [activeTitle, setActiveTitle] = useState('New Chat');
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState('');

  // Chat thread state
  const [messages, setMessages] = useState([]);
  const [loadingThread, setLoadingThread] = useState(false);
  const [question, setQuestion] = useState('');
  const [supplierId, setSupplierId] = useState(initialSupplierId);
  const [querying, setQuerying] = useState(false);
  const [queryError, setQueryError] = useState('');
  const endRef = useRef(null);

  // Document upload state
  const [title, setTitle] = useState('');
  const [file, setFile] = useState(null);
  const [rawText, setRawText] = useState('');
  const [uploading, setUploading] = useState(false);

  const docs = useApi(() => api.listDocuments(), []);
  const suppliers = useApi(() => api.listSuppliers({ page: 1, page_size: 50 }), []);

  const loadConversations = async () => {
    try {
      const list = await api.listConversations();
      setConversations(list);
      return list;
    } catch {
      return [];
    }
  };

  useEffect(() => {
    loadConversations();
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, querying]);

  const openConversation = async (convId) => {
    setQueryError('');
    setLoadingThread(true);
    try {
      const detail = await api.getConversation(convId);
      setActiveConvId(detail.id);
      setActiveTitle(detail.title);
      setMessages(detail.messages || []);
      if (detail.supplier_id) {
        setSupplierId(String(detail.supplier_id));
      }
    } catch (err) {
      setQueryError(err.message);
    } finally {
      setLoadingThread(false);
    }
  };

  const handleNewChat = () => {
    setActiveConvId(null);
    setActiveTitle('New Chat');
    setMessages([]);
    setQueryError('');
    setQuestion('');
    setSupplierId(initialSupplierId);
  };

  const handleAsk = async (e) => {
    e.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || querying) return;

    setQueryError('');
    setQuerying(true);
    // Show user message immediately for snappy chat UX
    const tempUserMsg = {
      id: `tmp-${Date.now()}`,
      role: 'user',
      content: trimmed,
      citations: [],
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setQuestion('');

    try {
      const res = await api.queryRag({
        question: trimmed,
        supplier_id: supplierId ? Number(supplierId) : null,
        conversation_id: activeConvId,
        top_k: 5,
      });

      const assistantMsg = {
        id: `asst-${Date.now()}`,
        role: 'assistant',
        content: res.answer,
        generation_mode: res.generation_mode,
        citations: res.citations || [],
        supplier_context: res.supplier_context,
        disclaimer: res.disclaimer,
      };
      setMessages((prev) => [...prev, assistantMsg]);
      setActiveConvId(res.conversation_id);
      setActiveTitle(res.conversation_title || activeTitle);
      if (res.supplier_context?.supplier_id && !supplierId) {
        setSupplierId(String(res.supplier_context.supplier_id));
      }
      await loadConversations();
    } catch (err) {
      // Remove optimistic user bubble on error so user can retry cleanly
      setMessages((prev) => prev.filter((m) => m.id !== tempUserMsg.id));
      setQuestion(trimmed);
      setQueryError(err.message);
    } finally {
      setQuerying(false);
    }
  };

  const startRename = (conv, e) => {
    e.stopPropagation();
    setEditingId(conv.id);
    setEditingTitle(conv.title);
  };

  const saveRename = async (convId, e) => {
    e?.stopPropagation();
    const clean = editingTitle.trim();
    if (!clean) {
      setEditingId(null);
      return;
    }
    try {
      const updated = await api.renameConversation(convId, clean);
      setConversations((prev) => prev.map((c) => (c.id === convId ? updated : c)));
      if (activeConvId === convId) setActiveTitle(updated.title);
    } finally {
      setEditingId(null);
    }
  };

  const handleDeleteConv = async (convId, e) => {
    e.stopPropagation();
    await api.deleteConversation(convId);
    setConversations((prev) => prev.filter((c) => c.id !== convId));
    if (activeConvId === convId) {
      handleNewChat();
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!title.trim() || (!file && !rawText.trim())) return;
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append('title', title.trim());
      fd.append('source_type', 'report');
      if (file) fd.append('file', file);
      if (rawText.trim()) fd.append('raw_text', rawText.trim());
      await api.uploadDocument(fd);
      setTitle('');
      setFile(null);
      setRawText('');
      setTimeout(() => docs.refetch(), 1200);
    } finally {
      setUploading(false);
    }
  };

  const starterPrompt =
    'Why is Pacific Wafer Corp considered high risk, and what historical disruptions support this assessment?';

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Disruption Intelligence (RAG Chat)</h1>
        <p className="text-xs text-slate-500">
          Persistent multi-turn conversations powered by Gemini, pgvector hybrid search, and live supplier ML scores.
        </p>
      </div>

      <div className="card grid h-[calc(100vh-190px)] min-h-[560px] grid-cols-1 overflow-hidden lg:grid-cols-12">
        {/* ChatGPT-style Left Sidebar */}
        <aside className="flex flex-col border-b border-slate-200 bg-slate-50 lg:col-span-3 lg:border-b-0 lg:border-r">
          <div className="flex border-b border-slate-200 p-2">
            <button
              onClick={() => setSidebarTab('chats')}
              className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${
                sidebarTab === 'chats' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              Chats ({conversations.length})
            </button>
            <button
              onClick={() => setSidebarTab('docs')}
              className={`flex-1 rounded-md py-1.5 text-xs font-medium transition ${
                sidebarTab === 'docs' ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              Documents ({docs.data?.length || 0})
            </button>
          </div>

          {sidebarTab === 'chats' ? (
            <div className="flex flex-1 flex-col overflow-hidden p-3">
              <button onClick={handleNewChat} className="btn-primary mb-3 w-full py-2 text-xs">
                <Plus className="h-3.5 w-3.5" /> New Chat
              </button>

              <div className="flex-1 space-y-1 overflow-y-auto pr-1">
                {conversations.length === 0 ? (
                  <p className="px-2 py-6 text-center text-[11px] text-slate-400">
                    Your saved conversations will appear here.
                  </p>
                ) : (
                  conversations.map((conv) => {
                    const isActive = conv.id === activeConvId;
                    const isEditing = conv.id === editingId;
                    return (
                      <div
                        key={conv.id}
                        onClick={() => !isEditing && openConversation(conv.id)}
                        className={`group flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-xs transition ${
                          isActive
                            ? 'bg-slate-900 text-white'
                            : 'text-slate-700 hover:bg-slate-200/70'
                        }`}
                      >
                        <MessageSquare className="h-3.5 w-3.5 shrink-0 opacity-70" />
                        {isEditing ? (
                          <div className="flex flex-1 items-center gap-1" onClick={(e) => e.stopPropagation()}>
                            <input
                              autoFocus
                              value={editingTitle}
                              onChange={(e) => setEditingTitle(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') saveRename(conv.id, e);
                                if (e.key === 'Escape') setEditingId(null);
                              }}
                              className="w-full rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs text-slate-900 focus:outline-none"
                            />
                            <button
                              onClick={(e) => saveRename(conv.id, e)}
                              className="rounded p-0.5 hover:bg-slate-700"
                              title="Save"
                            >
                              <Check className="h-3 w-3" />
                            </button>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setEditingId(null);
                              }}
                              className="rounded p-0.5 hover:bg-slate-700"
                              title="Cancel"
                            >
                              <X className="h-3 w-3" />
                            </button>
                          </div>
                        ) : (
                          <>
                            <span className="flex-1 truncate" title={conv.title}>
                              {conv.title}
                            </span>
                            <div className={`flex items-center gap-0.5 ${isActive ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'}`}>
                              <button
                                onClick={(e) => startRename(conv, e)}
                                className={`rounded p-1 ${isActive ? 'hover:bg-slate-700' : 'hover:bg-slate-300'}`}
                                title="Rename chat"
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                              <button
                                onClick={(e) => handleDeleteConv(conv.id, e)}
                                className={`rounded p-1 ${isActive ? 'hover:bg-red-600' : 'hover:bg-red-100 hover:text-red-700'}`}
                                title="Delete chat"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          ) : (
            <div className="flex-1 space-y-4 overflow-y-auto p-3">
              <form onSubmit={handleUpload} className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
                <h2 className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                  <Upload className="h-3.5 w-3.5" /> Ingest Document
                </h2>
                <input
                  required
                  placeholder="Document Title"
                  className="input-field py-1.5 text-xs"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
                <input
                  type="file"
                  accept=".pdf,.md,.txt"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                  className="w-full text-[11px] text-slate-600"
                />
                <textarea
                  rows={2}
                  placeholder="...or paste report text"
                  className="input-field py-1.5 text-xs"
                  value={rawText}
                  onChange={(e) => setRawText(e.target.value)}
                />
                <button type="submit" disabled={uploading} className="btn-primary w-full py-1.5 text-xs">
                  {uploading ? 'Queued...' : 'Queue Ingestion'}
                </button>
              </form>

              <div className="space-y-2">
                <div className="flex items-center justify-between px-1">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Indexed
                  </span>
                  <button onClick={docs.refetch} className="text-[11px] text-slate-500 hover:underline">
                    Refresh
                  </button>
                </div>
                {(docs.data || []).length === 0 ? (
                  <p className="px-1 text-[11px] text-slate-400">No documents indexed yet.</p>
                ) : (
                  docs.data.map((d) => (
                    <div key={d.id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 bg-white p-2">
                      <div className="min-w-0">
                        <p className="flex items-center gap-1 truncate text-[11px] font-medium text-slate-900">
                          <FileText className="h-3 w-3 shrink-0 text-slate-400" />
                          {d.title}
                        </p>
                        <p className="text-[10px] text-slate-500">
                          {d.status} · {d.chunk_count} chunks
                        </p>
                      </div>
                      <button
                        onClick={async () => {
                          await api.deleteDocument(d.id);
                          docs.refetch();
                        }}
                        className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        title="Delete document"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </aside>

        {/* Main Conversation View */}
        <section className="flex flex-col overflow-hidden bg-white lg:col-span-9">
          {/* Thread Header */}
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-slate-900">{activeTitle}</p>
              <p className="text-[11px] text-slate-500">
                {activeConvId ? `Conversation #${activeConvId} · saved to Neon` : 'Start typing to begin a saved conversation'}
              </p>
            </div>
            <select
              className="input-field w-52 py-1.5 text-xs"
              value={supplierId}
              onChange={(e) => setSupplierId(e.target.value)}
            >
              <option value="">Auto-detect supplier</option>
              {(suppliers.data?.items || []).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code} — {s.name}
                </option>
              ))}
            </select>
          </div>

          {/* Scrollable Messages */}
          <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
            {loadingThread ? (
              <p className="py-12 text-center text-xs text-slate-400">Loading conversation...</p>
            ) : messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <div className="rounded-full bg-slate-100 p-3 text-slate-600">
                  <MessageSquare className="h-5 w-5" />
                </div>
                <h2 className="mt-3 text-sm font-semibold text-slate-900">Ask about supplier risks &amp; disruptions</h2>
                <p className="mt-1 max-w-md text-xs text-slate-500">
                  You can ask natural follow-ups like <em>&ldquo;Why is that supplier risky?&rdquo;</em> or{' '}
                  <em>&ldquo;What delays happened last year?&rdquo;</em> — every chat is saved automatically.
                </p>
                <button
                  type="button"
                  onClick={() => setQuestion(starterPrompt)}
                  className="mt-4 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2 text-xs text-slate-700 transition hover:bg-slate-100"
                >
                  Try: &ldquo;{starterPrompt}&rdquo;
                </button>
              </div>
            ) : (
              messages.map((m) =>
                m.role === 'user' ? (
                  <div key={m.id} className="flex justify-end">
                    <div className="max-w-2xl rounded-2xl rounded-br-sm bg-slate-900 px-4 py-2.5 text-sm text-white">
                      {m.content}
                    </div>
                  </div>
                ) : (
                  <div key={m.id} className="flex justify-start">
                    <div className="w-full max-w-3xl space-y-3 rounded-2xl rounded-bl-sm border border-slate-200 bg-slate-50 px-5 py-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-slate-800">
                          Sentinel Assistant
                          {m.supplier_context?.code ? ` · ${m.supplier_context.code} (${m.supplier_context.name})` : ''}
                        </span>
                        {m.generation_mode && (
                          <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium uppercase text-slate-500">
                            {m.generation_mode}
                          </span>
                        )}
                      </div>

                      <div className="break-words text-sm leading-relaxed text-slate-800">
                        <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                          {m.content}
                        </ReactMarkdown>
                      </div>

                      <FactVsModelBanner kind="fact">
                        {m.disclaimer ||
                          'Documentary excerpts are retrieved sources; ML risk probabilities are model predictions.'}
                      </FactVsModelBanner>

                      {m.citations?.length > 0 && (
                        <details className="rounded-lg border border-slate-200 bg-white p-2.5">
                          <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                            Retrieved Sources ({m.citations.length})
                          </summary>
                          <div className="mt-2.5 space-y-2">
                            {m.citations.map((c, ci) => (
                              <div key={ci} className="rounded border border-slate-100 bg-slate-50 p-2.5">
                                <div className="flex items-center justify-between gap-2 text-xs">
                                  <span className="font-semibold text-slate-900">
                                    [{ci + 1}] {c.document_title}
                                  </span>
                                  <span className="font-mono text-[10px] text-slate-500">
                                    score {Number(c.similarity_score).toFixed(2)}
                                  </span>
                                </div>
                                <p className="mt-1 text-xs text-slate-600">{c.excerpt}</p>
                                <p className="mt-1 text-[10px] text-slate-400">
                                  {c.source_name} · Chunk #{c.chunk_index}
                                </p>
                              </div>
                            ))}
                          </div>
                        </details>
                      )}
                    </div>
                  </div>
                )
              )
            )}

            {querying && (
              <div className="flex justify-start">
                <div className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-500">
                  Retrieving sources &amp; thinking...
                </div>
              </div>
            )}
            <div ref={endRef} />
          </div>

          {/* Sticky Composer */}
          <form onSubmit={handleAsk} className="border-t border-slate-200 bg-white p-4">
            {queryError && (
              <div className="mb-3">
                <ErrorBanner message={queryError} />
              </div>
            )}
            <div className="flex gap-2">
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question or follow up on the previous supplier..."
                className="input-field"
                disabled={querying}
              />
              <button type="submit" disabled={querying || !question.trim()} className="btn-primary shrink-0">
                <Send className="h-4 w-4" />
                {querying ? 'Sending...' : 'Send'}
              </button>
            </div>
          </form>
        </section>
      </div>
    </div>
  );
}
