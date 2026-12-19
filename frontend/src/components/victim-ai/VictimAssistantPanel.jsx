import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { UI_TEXT } from "./i18n/translations";
import SuggestionCard from "./SuggestionCard";
import AssistantAnswer, { PromptChips } from "@/components/common/AssistantAnswer";
import { fetchOverview, fetchChatHistory, sendChatMessage, markSuggestionRead } from "./services/api";

export default function VictimAssistantPanel() {
  const [lang, setLang] = useState("en");
  const [topic, setTopic] = useState(null);
  const [suggestions, setSuggestions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [messages, setMessages] = useState([]);
  const [history, setHistory] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  const labels = UI_TEXT[lang] || UI_TEXT.en;
  const unreadCount = suggestions.filter((s) => !s.read_status).length;

  const load = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    setLoadError("");
    try {
      const overview = await fetchOverview().catch(() => null);
      if (overview) {
        setTopic(overview);
        setSuggestions(Array.isArray(overview.suggestions) ? overview.suggestions : []);
      } else {
        const hist = await fetchChatHistory().catch(() => null);
        setHistory(Array.isArray(hist?.history) ? hist.history : []);
      }
      const hist = await fetchChatHistory().catch(() => null);
      if (hist) setHistory(Array.isArray(hist.history) ? hist.history : []);
    } catch (err) {
      setLoadError(err?.message || "Unable to load your assistant updates.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Keep the proactive briefing and suggestions fresh while the page is open.
  useEffect(() => {
    const timer = setInterval(() => load({ silent: true }), 30000);
    return () => clearInterval(timer);
  }, [load]);

  async function handleSend(text) {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setMessages((prev) => [...prev, { role: "user", text: msg }]);
    setInput("");
    setSending(true);
    try {
      const res = await sendChatMessage(msg, lang);
      setMessages((prev) => [...prev, {
        role: "assistant",
        text: res.answer,
        structured: res.structured || null,
        suggested_prompts: res.suggested_prompts || [],
      }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", text: "Unable to reach the assistant right now. If you are in danger, call local emergency services directly (112)." },
      ]);
    } finally {
      setSending(false);
    }
  }

  async function handleMarkRead(id) {
    setSuggestions((prev) => prev.map((s) => (s.suggestion_id === id ? { ...s, read_status: true } : s)));
    try {
      await markSuggestionRead(id);
    } catch {
      // Keep UI responsive; reload will reconcile with the server.
    }
  }

  const proactivePrompts = topic?.prompts || labels.quickActions;

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <div>
          <h1 className="text-lg font-bold text-slate-900">
            {labels.title}
            {unreadCount > 0 && (
              <span className="ml-2 rounded-full bg-sky-600 px-2 py-0.5 text-xs text-white">{unreadCount} new</span>
            )}
          </h1>
          <p className="text-xs text-slate-600">{labels.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => load()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={loading ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" /> Refresh
          </button>
          <select
            value={lang}
            onChange={(e) => setLang(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
            aria-label="Language selector"
          >
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="mr">मराठी</option>
          </select>
        </div>
      </header>

      {/* Proactive citizen briefing: greeting, situational next steps and suggested questions */}
      <section className="rounded-xl border border-[#0D9488]/25 bg-gradient-to-br from-[#10243A] to-[#0D9488] p-4 text-white" aria-label="Proactive assistant briefing">
        <div className="flex items-start gap-2.5">
          <Sparkles className="mt-0.5 h-5 w-5 shrink-0 text-teal-200" aria-hidden="true" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">
              {loading && !topic ? "Checking your reports and safety status…" : (topic?.greeting || "I'm your AEGIS citizen assistant. I can guide you step by step and follow up on your reports and SOS alerts.")}
            </p>
            {Array.isArray(topic?.next_steps) && topic.next_steps.length > 0 && (
              <ul className="mt-2 space-y-1 text-xs text-blue-50">
                {topic.next_steps.map((step, i) => (
                  <li key={i} className="flex gap-1.5">
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-teal-200" aria-hidden="true" />
                    <span>{step}</span>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-3">
              <PromptChips prompts={proactivePrompts} onPrompt={handleSend} dark />
            </div>
            <p className="mt-3 flex items-center gap-1.5 text-[11px] text-blue-100/90">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              In immediate danger call 112 and use SOS — the assistant does not dispatch responders.
            </p>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-800">{labels.proactiveHeader}</h2>
        {loading && <p className="text-sm text-slate-500">Loading your updates…</p>}
        {loadError && <p className="text-sm text-red-600">{loadError}</p>}
        {!loading && !loadError && suggestions.length === 0 && (
          <p className="rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-600">
            No updates yet. When you submit a report, SOS or family assistance request, guidance related to it will appear here.
          </p>
        )}
        {suggestions.map((s) => (
          <SuggestionCard
            key={s.suggestion_id}
            item={s}
            labels={labels}
            onMarkRead={handleMarkRead}
            onAskMore={(item) => handleSend(`Can you explain this update: ${item.title}?`)}
          />
        ))}
      </section>

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-800">{labels.chatHeader}</h2>
        <div className="flex flex-wrap gap-2">
          {labels.quickActions.slice(0, 3).map((q) => (
            <button
              key={q}
              onClick={() => handleSend(q)}
              className="rounded-full border border-slate-300 px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-100"
            >
              {q}
            </button>
          ))}
        </div>
        <div className="max-h-96 space-y-2 overflow-y-auto border-t border-slate-100 pt-3">
          {history.map((m, i) => (
            <div
              key={`h-${i}`}
              className={`whitespace-pre-line rounded-lg p-2.5 text-sm ${
                m.role === "user" ? "ml-8 bg-sky-50 text-sky-900" : "mr-8 bg-slate-100 text-slate-900"
              }`}
            >
              {m.message}
            </div>
          ))}
          {messages.map((m, i) => (
            <div
              key={i}
              className={`rounded-lg p-2.5 text-sm ${
                m.role === "user" ? "ml-8 bg-sky-50 text-sky-900" : "mr-8 bg-slate-100 text-slate-900"
              }`}
            >
              {m.role === "user"
                ? <p className="whitespace-pre-line">{m.text}</p>
                : <AssistantAnswer message={{ content: m.text, structured: m.structured, suggested_prompts: m.suggested_prompts }} onPrompt={handleSend} compact />}
            </div>
          ))}
        </div>
        <div className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSend()}
            placeholder={labels.placeholder}
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            onClick={() => handleSend()}
            disabled={sending}
            className="rounded-lg bg-sky-600 px-4 py-2 text-sm font-medium text-white hover:bg-sky-700 disabled:opacity-50"
          >
            {sending ? "…" : labels.send}
          </button>
        </div>
      </section>
    </div>
  );
}
