import { useState } from 'react';
import { MessageSquare, Send } from 'lucide-react';
import { askFoodResourcesAI } from './api.js';

/**
 * Grounded Food & Resources AI chat. Answers come only from the live AEGIS
 * snapshot loaded by the backend (the client cannot submit its own data).
 */
export function FoodResourcesChat({ getToken, token, baseUrl, fetchImpl }) {
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  const submit = async (event) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      setError({ message: 'Please enter a question.' });
      return;
    }
    setAsking(true);
    setError(null);
    try {
      const payload = await askFoodResourcesAI(trimmed, { getToken, token, baseUrl, fetchImpl });
      if (!payload || typeof payload.answer !== 'string') {
        throw new Error('The server response did not include an answer.');
      }
      setResult(payload.chat ? { ...payload.chat, answer: payload.answer } : { answer: payload.answer });
    } catch (err) {
      setError(err);
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="rounded-xl border border-[#E2E8F0] bg-white p-4">
      <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-[#10243A]">
        <MessageSquare className="h-4 w-4" aria-hidden="true" /> Ask Food &amp; Resources AI
      </h3>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <label htmlFor="fr-ai-question" className="sr-only">
          Ask a question about AEGIS Food &amp; Resources data
        </label>
        <input
          id="fr-ai-question"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
          placeholder="e.g. Where are the current shortages?"
          className="min-w-[220px] flex-1 rounded-md border border-[#E2E8F0] px-3 py-1.5 text-sm"
          disabled={asking}
        />
        <button
          type="submit"
          disabled={asking}
          className="inline-flex items-center gap-1 rounded-md bg-[#16A34A] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#15803D] disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" aria-hidden="true" />
          {asking ? 'Asking…' : 'Ask'}
        </button>
      </form>
      {asking && (
        <p role="status" className="mt-2 text-xs text-[#64748B]">
          Checking live AEGIS data…
        </p>
      )}
      {error && (
        <p role="alert" className="mt-2 rounded-md border border-red-200 bg-red-50 p-2 text-xs text-red-800">
          {error.message || 'Question failed.'}
          {error.code ? ` (${error.code})` : ''}
        </p>
      )}
      {result && (
        <div className="mt-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-sm text-[#334155]">
          <p>{result.answer}</p>
          <p className="mt-2 text-[11px] text-[#64748B]">
            Grounded: {result.grounded ? 'yes — from AEGIS data' : 'no'} · data status: {result.data_status || 'unknown'} · intent:{' '}
            {result.intent || 'unknown'}
            {result.generated_at ? ` · generated ${result.generated_at}` : ''}
          </p>
          {result.warning && <p className="mt-1 text-[11px] font-semibold text-amber-800">{result.warning}</p>}
          <p className="mt-1 text-[11px] text-[#64748B]">
            Reported figures are unverified unless marked verified. Answers are decision support only; officer approval is required before any action.
          </p>
        </div>
      )}
    </div>
  );
}

export default FoodResourcesChat;
