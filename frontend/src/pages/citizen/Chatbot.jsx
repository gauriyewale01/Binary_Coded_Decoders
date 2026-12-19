import { useState } from 'react';
import { Bot, Send, PhoneCall, ShieldAlert, LoaderCircle } from 'lucide-react';
import { PageTitle } from '@/components/common/Feedback';
import AssistantAnswer, { PromptChips } from '@/components/common/AssistantAnswer';
import { request } from '@/services/api';
import { useAuth } from '@/context/AuthContext';
import { EMERGENCY_NUMBER } from '@/utils/constants';

const QUICK_PROMPTS = [
  'What should I do in a flood right now?',
  'How do I send an SOS?',
  'What should I do in a fire?',
  'What happens after I submit a report?',
];

const WELCOME = {
  role: 'assistant',
  content: 'Tell me what is happening and I will give clear, ordered safety steps. In immediate danger, call 112 and use SOS.',
  structured: {
    title: 'AEGIS Citizen Assistant',
    summary: 'I give step-by-step safety guidance for floods, fires, earthquakes, landslides, cyclones, medical and security emergencies, and explain how to use the citizen portal.',
    steps: [],
    sections: [],
    do_not: [],
    next_questions: QUICK_PROMPTS,
  },
  suggested_prompts: QUICK_PROMPTS,
};

export default function Chatbot() {
  const { user } = useAuth();
  const [messages, setMessages] = useState([WELCOME]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const send = async (raw) => {
    const text = (raw ?? input).trim();
    if (!text || busy) return;
    const next = [...messages, { role: 'user', content: text }];
    setMessages(next);
    setInput('');
    setBusy(true);
    setError('');
    try {
      const path = user ? '/api/v1/assistant/chat' : '/api/v1/public/assistant/chat';
      const { data } = await request(path, {
        method: 'POST',
        body: {
          message: text,
          history: next.slice(-12).map(({ role, content }) => ({ role, content })),
          language: 'en',
          context: `citizen safety page; role=${user?.role || 'guest'}`,
        },
      });
      setMessages((old) => [...old, {
        role: 'assistant',
        content: data.answer || 'I could not prepare an answer.',
        structured: data.structured || null,
        suggested_prompts: data.suggested_prompts || [],
      }]);
    } catch (err) {
      setError(err.message || 'The safety assistant is temporarily unavailable.');
      setMessages((old) => [...old, {
        role: 'assistant',
        content: 'I cannot reach the assistant right now. For immediate danger, call 112 and use SOS.',
      }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageTitle title="AI safety assistant" />
      <div className="rounded-xl border border-blue-100 bg-blue-50 p-3 text-sm text-blue-950">
        <div className="flex items-center gap-2 font-semibold"><ShieldAlert className="h-4 w-4" />Safety guidance only</div>
        <p className="mt-1">Guidance is informational and never confirms dispatch. In an emergency call {EMERGENCY_NUMBER} and use SOS.</p>
      </div>
      <section className="panel overflow-hidden">
        <div className="flex items-center gap-3 border-b border-surface-line p-4">
          <span className="rounded-xl bg-navy-900 p-2 text-white"><Bot /></span>
          <div>
            <b className="block">AEGIS Citizen Assistant</b>
            <span className="text-xs text-slate-500">Role-aware safety guidance for citizens</span>
          </div>
        </div>
        <div className="max-h-[55vh] min-h-[300px] space-y-3 overflow-y-auto bg-slate-50 p-4" aria-live="polite">
          {messages.map((m, i) => (
            <div key={i} className={`max-w-[92%] rounded-xl p-3 text-sm ${m.role === 'user' ? 'ml-auto bg-navy-900 text-white' : 'border border-slate-200 bg-white text-slate-800'}`}>
              {m.role === 'user'
                ? <p className="whitespace-pre-wrap">{m.content}</p>
                : <AssistantAnswer message={m} onPrompt={send} compact />}
            </div>
          ))}
          {busy && <div className="flex items-center gap-2 text-xs text-slate-500"><LoaderCircle className="h-4 w-4 animate-spin" />Preparing safety guidance…</div>}
          {error && <p className="text-xs text-red-600">{error}</p>}
        </div>
        <div className="border-t border-surface-line p-4">
          <p className="mb-2 text-xs font-semibold text-slate-600">QUICK TOPICS</p>
          <div className="mb-3"><PromptChips prompts={QUICK_PROMPTS} onPrompt={send} /></div>
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
            <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Describe your emergency or ask a question…" className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm" />
            <button disabled={busy || !input.trim()} className="inline-flex items-center gap-2 rounded-lg bg-navy-900 px-4 text-sm font-semibold text-white disabled:opacity-50"><Send className="h-4 w-4" />Send</button>
          </form>
        </div>
      </section>
      <a href={`tel:${EMERGENCY_NUMBER}`} className="inline-flex items-center gap-2 text-sm font-bold text-alert-red"><PhoneCall className="h-4 w-4" />Call emergency services: {EMERGENCY_NUMBER}</a>
    </div>
  );
}
