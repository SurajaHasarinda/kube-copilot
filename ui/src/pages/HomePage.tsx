import React, { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { ApprovalInfo, ApprovalStatus, ThoughtStep } from '../types';
import { Send, Square, User, CheckCircle, XCircle, X, Ban } from 'lucide-react';
import MessageContent from '../components/MessageContent';
import ThoughtProcess from '../components/ThoughtProcess';
import { MentionItem, fetchClusterStructureMentions, fetchAnomalyMentions } from '../utils/contextCache';

export const CHAT_SESSION_KEY = 'chat.session';

interface Message {
    role: 'human' | 'agent';
    content: string;
    approvalInfo?: ApprovalInfo | null;
    approvalStatus?: ApprovalStatus;
    steps?: ThoughtStep[];
    running?: boolean;
    durationMs?: number;
}

const HomePage: React.FC = () => {
    const [messages, setMessages] = useState<Message[]>([]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const [fetchingHistory, setFetchingHistory] = useState(false);
    const [sessionId, setSessionId] = useState('');
    const [searchParams] = useSearchParams();
    const messagesEndRef = useRef<HTMLDivElement>(null);
    const inputRef = useRef<HTMLTextAreaElement>(null);
    const abortRef = useRef<AbortController | null>(null);

    const [mentionItems, setMentionItems] = useState<MentionItem[]>([]);
    const [mentionSearch, setMentionSearch] = useState<string | null>(null);
    const [mentionIndex, setMentionIndex] = useState(0);
    const [selectedContexts, setSelectedContexts] = useState<MentionItem[]>([]);

    useEffect(() => {
        let mounted = true;
        fetchAnomalyMentions().then(items => {
            if (mounted && items.length > 0) setMentionItems(prev => [...items, ...prev.filter(i => i.type !== 'anomaly')]);
        });
        fetchClusterStructureMentions().then(items => {
            if (mounted && items.length > 0) setMentionItems(prev => [...prev.filter(i => i.type === 'anomaly'), ...items]);
        });
        return () => { mounted = false; };
    }, []);

    const filteredMentions = React.useMemo(() => {
        if (mentionSearch === null) return [];
        const term = mentionSearch.toLowerCase();
        return mentionItems.filter(item => item.text.toLowerCase().includes(term) || item.name.toLowerCase().includes(term)).slice(0, 10);
    }, [mentionSearch, mentionItems]);

    useEffect(() => {
        const fromUrl = searchParams.get('session');
        const target = fromUrl || (sessionId ? '' : localStorage.getItem(CHAT_SESSION_KEY) || '');
        if (!target || target === sessionId) return;

        abortRef.current?.abort();
        setSessionId(target);
        setMessages([]);
        setFetchingHistory(true);
        api.getSessionHistory(target).then(res => {
            setMessages(res.messages.map(m => ({
                role: m.role,
                content: m.content,
                steps: m.steps,
                approvalInfo: m.approval_info,
                approvalStatus: m.approval_status,
            })));
        }).catch(() => {
            if (fromUrl) {
                setMessages([{ role: 'agent', content: '❌ Failed to load session history.' }]);
            } else {
                localStorage.removeItem(CHAT_SESSION_KEY);
                setSessionId('');
            }
        }).finally(() => setFetchingHistory(false));
    }, [searchParams]);

    useEffect(() => {
        if (sessionId) localStorage.setItem(CHAT_SESSION_KEY, sessionId);
    }, [sessionId]);

    useEffect(() => { messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

    useLayoutEffect(() => {
        const el = inputRef.current;
        if (!el) return;
        el.style.height = 'auto';
        el.style.height = el.scrollHeight ? `${el.scrollHeight}px` : '';
    }, [input]);

    const updateLastMessage = (patch: (m: Message) => Partial<Message>) => {
        setMessages(prev => {
            const msgs = [...prev];
            const last = msgs.length - 1;
            msgs[last] = { ...msgs[last], ...patch(msgs[last]) };
            return msgs;
        });
    };

    const runStream = async (url: string, body: object) => {
        const controller = new AbortController();
        abortRef.current = controller;
        const startedAt = Date.now();
        let finished = false;

        const finish = (patch: (m: Message) => Partial<Message>) => {
            finished = true;
            updateLastMessage(m => ({ running: false, durationMs: Date.now() - startedAt, ...patch(m) }));
        };

        setMessages(prev => [...prev, { role: 'agent', content: '', steps: [], running: true }]);
        setLoading(true);

        try {
            const res = await fetch(url, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${localStorage.getItem('token')}`,
                },
                body: JSON.stringify(body),
                signal: controller.signal,
            });

            if (!res.ok || !res.body) {
                finish(() => ({ content: '❌ Failed to communicate with the agent.' }));
                return;
            }

            const reader = res.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });
                const parts = buffer.split('\n\n');
                buffer = parts.pop() || '';

                for (const part of parts) {
                    const dataLine = part.split('\n').find(line => line.startsWith('data: '));
                    if (!dataLine) continue;

                    let data;
                    try { data = JSON.parse(dataLine.slice(6)); } catch { continue; }

                    if (data.type === 'metadata') {
                        if (data.session_id) setSessionId(data.session_id);
                    } else if (data.type === 'thought') {
                        const step: ThoughtStep = { step: data.step || 'thinking', content: data.content || '', tool: data.tool, args: data.args };
                        updateLastMessage(m => ({ steps: [...(m.steps || []), step] }));
                    } else if (['response', 'error', 'approval_required'].includes(data.type)) {
                        const approvalInfo = data.type === 'approval_required' ? data.approval_info : null;
                        finish(() => ({ content: data.content || '', approvalInfo }));
                    }
                }
            }

            if (!finished) finish(m => ({ content: m.content || '⚠️ The agent finished without a response.' }));
        } catch {
            finish(() => ({ content: controller.signal.aborted ? '_Stopped._' : '❌ Failed to communicate with the agent.' }));
        } finally {
            if (abortRef.current === controller) abortRef.current = null;
            setLoading(false);
        }
    };

    const stop = () => {
        abortRef.current?.abort();
        if (sessionId) api.cancelRun(sessionId);
    };

    const handleSend = () => {
        if (loading || fetchingHistory || (!input.trim() && selectedContexts.length === 0)) return;
        const contextStr = selectedContexts.map(c => c.text).join(' ');
        const namespaces = Array.from(new Set(selectedContexts.map(c => c.namespace).filter(Boolean))) as string[];
        const userText = [contextStr, input.trim()].filter(Boolean).join(' ');
        setInput('');
        setSelectedContexts([]);
        setMessages(prev => [...prev, { role: 'human', content: userText }]);
        runStream('/api/v1/chat/stream', {
            message: userText,
            session_id: sessionId,
            namespace: namespaces.length === 1 ? namespaces[0] : '',
        });
    };

    const handleApprove = (msgIndex: number, approved: boolean) => {
        setMessages(prev => prev.map((m, i) => i === msgIndex ? { ...m, approvalStatus: approved ? 'approved' : 'denied' } : m));
        runStream('/api/v1/chat/approve/stream', { session_id: sessionId, approved });
    };

    const handleInputChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
        const val = e.target.value;
        setInput(val);
        const cursor = e.target.selectionStart || 0;
        const match = val.slice(0, cursor).match(/@([\w./-]*)$/);
        if (match) { setMentionSearch(match[1]); setMentionIndex(0); }
        else setMentionSearch(null);
    };

    const insertMention = (item: MentionItem) => {
        if (!inputRef.current) return;
        const cursor = inputRef.current.selectionStart || 0;
        const textAfterCursor = input.slice(cursor);
        const match = input.slice(0, cursor).match(/@([\w./-]*)$/);
        if (match) {
            const index = match.index!;
            setInput(input.slice(0, index) + textAfterCursor);
            setMentionSearch(null);
            setSelectedContexts(prev => prev.find(c => c.text === item.text) ? prev : [...prev, item]);
            setTimeout(() => {
                if (inputRef.current) { inputRef.current.focus(); inputRef.current.setSelectionRange(index, index); }
            }, 0);
        }
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
        if (e.key === 'Backspace' && input === '' && selectedContexts.length > 0) {
            setSelectedContexts(prev => prev.slice(0, -1));
            return;
        }
        if (mentionSearch !== null && filteredMentions.length > 0) {
            if (e.key === 'ArrowDown') { e.preventDefault(); setMentionIndex(prev => Math.min(prev + 1, filteredMentions.length - 1)); return; }
            if (e.key === 'ArrowUp') { e.preventDefault(); setMentionIndex(prev => Math.max(prev - 1, 0)); return; }
            if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); insertMention(filteredMentions[mentionIndex]); return; }
            if (e.key === 'Escape') { setMentionSearch(null); return; }
        }
        if (e.key === 'Escape' && loading) { e.preventDefault(); stop(); return; }
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
    };

    const getMentionTypeColor = (type: string) => {
        switch (type) {
            case 'namespace': return 'bg-blue-900/30 text-blue-400';
            case 'pod': return 'bg-green-900/30 text-green-400';
            case 'deployment': return 'bg-purple-900/30 text-purple-400';
            case 'anomaly': return 'bg-red-900/30 text-red-400';
            default: return 'bg-slate-700 text-slate-400';
        }
    };

    const renderApprovalStatus = (status: ApprovalStatus) => {
        if (status === 'approved') {
            return (
                <div className="flex items-center gap-2 px-4 py-2.5 rounded-lg border-2 bg-green-900/20 border-green-500/30 text-green-400">
                    <CheckCircle size={16} /><span className="text-sm font-semibold">Action Approved</span>
                </div>
            );
        }
        if (status === 'denied') {
            return (
                <div className="flex items-center gap-2 px-4 py-2.5 rounded-lg border-2 bg-red-900/20 border-red-500/30 text-red-400">
                    <XCircle size={16} /><span className="text-sm font-semibold">Action Denied</span>
                </div>
            );
        }
        return (
            <div className="flex items-center gap-2 px-4 py-2.5 rounded-lg border-2 bg-slate-800/50 border-slate-600/40 text-slate-400">
                <Ban size={16} /><span className="text-sm font-semibold">Not executed</span>
            </div>
        );
    };

    return (
        <div className="flex-1 flex flex-col p-4 md:p-6 w-full max-w-5xl mx-auto animate-slide-up bg-slate-900">
            <div className="flex items-center justify-between pb-4 border-b border-slate-800">
                <div>
                    <h1 className="text-xl font-bold text-white flex items-center gap-2">
                        <img src="/kube-copilot.svg" alt="App Logo" className="w-6 h-6" /> KubeCopilot Chat
                    </h1>
                    <p className="text-sm text-slate-400">Session: {sessionId || 'New'}</p>
                </div>
            </div>

            <div className="flex-1 flex flex-col gap-4 py-4">
                {messages.length === 0 && !fetchingHistory && (
                    <div className="m-auto text-center text-slate-500 max-w-sm">
                        <img src="/kube-copilot.svg" alt="App Logo" className="w-12 h-12 mx-auto mb-4 opacity-30 grayscale" />
                        <p>Welcome to KubeCopilot. Ask me to diagnose a pod, list resources, or restart a deployment.</p>
                    </div>
                )}

                {messages.map((msg, i) => {
                    const isAgent = msg.role === 'agent';
                    const hasSteps = msg.running || !!msg.steps?.length;
                    if (isAgent && !msg.content && !msg.approvalInfo && !hasSteps) return null;
                    return (
                        <div key={i} className={`flex gap-3 ${isAgent ? '' : 'flex-row-reverse'}`}>
                            <div className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center ${isAgent ? 'bg-brand/20 text-brand' : 'bg-slate-700'}`}>
                                {isAgent ? <img src="/kube-copilot.svg" alt="Avatar" className="w-4 h-4" /> : <User size={16} />}
                            </div>
                            <div className={`max-w-[85%] min-w-0 rounded-lg p-3 ${isAgent ? 'flex-1 bg-slate-800/50 text-slate-300 border border-slate-700/50' : 'bg-slate-800 text-slate-200 whitespace-pre-wrap break-words'}`}>
                                {isAgent && <ThoughtProcess steps={msg.steps || []} running={!!msg.running} durationMs={msg.durationMs} />}
                                {msg.content && (
                                    <div className={isAgent && hasSteps ? 'mt-3 pt-3 border-t border-slate-700/40' : ''}>
                                        {isAgent ? <MessageContent content={msg.content} /> : msg.content}
                                    </div>
                                )}
                                {msg.approvalInfo && (
                                    <div className="mt-4 p-4 bg-slate-900 border border-warning/50 rounded-lg">
                                        <h3 className="text-warning font-semibold flex items-center gap-2 mb-2">⚠️ Action Approval Required</h3>
                                        <p className="text-sm text-slate-300 mb-3">{msg.approvalInfo.message}</p>
                                        <div className="bg-slate-800 p-3 rounded mb-4 max-h-40 overflow-auto text-xs font-mono text-slate-400">
                                            {msg.approvalInfo.actions.map((act, index) => (
                                                <div key={index} className="mb-2 last:mb-0">
                                                    <span className="text-brand">Tool:</span> {act.tool} <br />
                                                    <span className="text-brand">Args:</span> {JSON.stringify(act.args, null, 2)}
                                                </div>
                                            ))}
                                        </div>
                                        {msg.approvalStatus !== undefined && msg.approvalStatus !== null ? renderApprovalStatus(msg.approvalStatus) : (
                                            <div className="flex gap-2">
                                                <button onClick={() => handleApprove(i, true)} disabled={loading} className="flex items-center gap-1.5 bg-success/20 text-success hover:bg-success hover:text-white px-3 py-1.5 rounded transition-colors text-sm cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed">
                                                    <CheckCircle size={16} /> Approve
                                                </button>
                                                <button onClick={() => handleApprove(i, false)} disabled={loading} className="flex items-center gap-1.5 bg-danger/20 text-danger hover:bg-danger hover:text-white px-3 py-1.5 rounded transition-colors text-sm cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed">
                                                    <XCircle size={16} /> Deny
                                                </button>
                                            </div>
                                        )}
                                    </div>
                                )}
                            </div>
                        </div>
                    );
                })}

                {fetchingHistory && (
                    <div className="flex flex-col items-center justify-center p-8 gap-3 opacity-50">
                        <span className="text-brand w-5 h-5 border-2 border-brand/20 border-t-brand rounded-full animate-spin" />
                        <span className="text-xs text-slate-500 font-medium">Loading session history...</span>
                    </div>
                )}
                <div ref={messagesEndRef} />
            </div>

            <div className="pt-2 md:pt-4 mt-auto relative sticky bottom-0 bg-slate-900 pb-4 md:pb-2 z-10">
                {mentionSearch !== null && (
                    <div className="absolute bottom-full left-0 mb-2 w-full max-w-[calc(100vw-2rem)] sm:w-80 bg-slate-800 border border-slate-700 rounded-xl shadow-2xl overflow-hidden z-20 animate-slide-up">
                        <div className="px-3 py-2 bg-slate-900/50 border-b border-slate-700/50 flex justify-between items-center">
                            <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Attach Context</span>
                            {mentionItems.length === 0 && <span className="text-[10px] text-brand animate-pulse">Loading data...</span>}
                        </div>
                        <div className="max-h-60 overflow-y-auto custom-scrollbar p-1">
                            {filteredMentions.length > 0 ? filteredMentions.map((item, idx) => (
                                <button
                                    key={idx}
                                    title={`${item.name}\n${item.text}`}
                                    onMouseDown={e => { e.preventDefault(); insertMention(item); }}
                                    className={`w-full text-left px-3 py-2 rounded-lg flex flex-col gap-0.5 transition-colors cursor-pointer ${idx === mentionIndex ? 'bg-brand/20 border border-brand/30' : 'hover:bg-slate-700/50 border border-transparent'}`}
                                >
                                    <div className="flex justify-between items-center">
                                        <span className={`text-sm font-medium ${idx === mentionIndex ? 'text-brand' : 'text-slate-200'} truncate mr-2`}>{item.name}</span>
                                        <span className={`text-[10px] uppercase font-bold px-1.5 py-0.5 rounded shrink-0 ${getMentionTypeColor(item.type)}`}>{item.type}</span>
                                    </div>
                                    <span className="text-xs text-slate-500 font-mono truncate">{item.text}</span>
                                </button>
                            )) : (
                                <div className="p-4 flex flex-col items-center justify-center text-slate-500 gap-2">
                                    <span className="text-sm">No references found</span>
                                </div>
                            )}
                        </div>
                    </div>
                )}

                <div className="relative flex flex-wrap items-center bg-slate-800 border border-slate-700 rounded-lg p-2 pr-12 focus-within:border-brand transition-colors min-h-[58px]">
                    {selectedContexts.map((ctx, idx) => (
                        <div key={idx} className="flex items-center gap-1.5 bg-brand/20 text-brand border border-brand/30 text-sm font-medium px-2 py-1.5 rounded-md mb-1 mr-2 mt-1 shadow-sm">
                            {ctx.text}
                            <button onClick={() => setSelectedContexts(prev => prev.filter(c => c.text !== ctx.text))} aria-label={`Remove ${ctx.text}`} className="hover:text-white transition-colors cursor-pointer text-brand/70">
                                <X size={14} />
                            </button>
                        </div>
                    ))}
                    <textarea
                        ref={inputRef} rows={1} value={input}
                        onChange={handleInputChange} onKeyDown={handleKeyDown}
                        aria-label="Message KubeCopilot"
                        placeholder={selectedContexts.length === 0 ? "Ask KubeCopilot... (Type @ to attach context, Shift+Enter for a new line)" : ""}
                        className="flex-1 min-w-[200px] bg-transparent text-white focus:outline-none p-2 placeholder-slate-500 text-base resize-none max-h-52 overflow-y-auto custom-scrollbar"
                    />
                    {loading ? (
                        <button
                            onClick={stop}
                            aria-label="Stop"
                            title="Stop (Esc)"
                            className="absolute right-2 bottom-2 text-danger hover:text-white bg-slate-800 hover:bg-danger rounded-md p-2 transition-colors cursor-pointer z-10"
                        >
                            <Square size={20} fill="currentColor" />
                        </button>
                    ) : (
                        <button
                            onClick={handleSend}
                            aria-label="Send"
                            disabled={fetchingHistory || (!input.trim() && selectedContexts.length === 0)}
                            className="absolute right-2 bottom-2 text-brand hover:text-white bg-slate-800 hover:bg-brand rounded-md p-2 transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed z-10"
                        >
                            <Send size={20} />
                        </button>
                    )}
                </div>
            </div>
        </div>
    );
};

export default HomePage;
