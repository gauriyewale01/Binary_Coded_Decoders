import { useState } from 'react';
import { Send } from 'lucide-react';
import { AdminAiApiError, askAdminAi } from './api';
import { formatTimestamp } from './format';

export function AdminAiChat({ getToken, disabled = false }) {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [answer, setAnswer] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (!question.trim() || loading || disabled) return;
    setLoading(true);
    setError(null);
    try {
      const response = await askAdminAi(question, { getToken });
      if (!response || typeof response.answer !== 'string') {
        throw new AdminAiApiError('Server returned an invalid chat response', { code: 'INVALID_RESPONSE' });
      }
      setAnswer(response.chat || { answer: response.answer });
    } catch (err) {
      setError(
        err instanceof AdminAiApiError
          ? err.message
          : 'Unable to reach the Administration AI assistant. Please try again.'
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="rounded-xl border border-[#E2E8F0] bg-white p-4" aria-labelledby="admin-ai-chat-heading">
      <h3 id="admin-ai-chat-heading" className="text-sm font-bold text-[#10243A]">Administration AI assistant</h3>
      <p className="mt-1 text-[11px] text-[#64748B]">
        Answers use authorised AEGIS data only and state missing, outdated or unverified information. AI does not
        assign departments or dispatch resources.
      </p>
      <form onSubmit={handleSubmit} className="mt-3 flex flex-col gap-2 sm:flex-row">
        <label htmlFor="admin-ai-question" className="sr-only">
          Ask about current incidents, priorities, departments or response status
        </label>
        <input
          id="admin-ai-question"
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={1000}
          disabled={disabled || loading}
          placeholder="Ask about current incidents, priorities, departments or response status"
          className="w-full rounded-lg border border-[#CBD5E1] px-3 py-2 text-sm text-[#10243A] focus:border-[#10243A] focus:outline-none disabled:bg-[#F8FAFC]"
        />
        <button
          type="submit"
          disabled={disabled || loading || !question.trim()}
          className="inline-flex items-center justify-center gap-1 rounded-lg bg-[#10243A] px-3 py-2 text-sm font-semibold text-white hover:bg-[#1E3A5F] disabled:opacity-60"
        >
          <Send className="h-4 w-4" aria-hidden="true" />
          {loading ? 'Asking…' : 'Ask'}
        </button>
      </form>

      {loading && (
        <p className="mt-2 text-xs text-[#64748B]" role="status" aria-live="polite" aria-busy="true">
          Checking authorised AEGIS data…
        </p>
      )}
      {error && (
        <p className="mt-2 rounded-lg border border-red-200 bg-red-50 p-2 text-xs text-red-900" role="alert">
          {error}
        </p>
      )}
      {answer && (
        <div className="mt-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs text-[#334155]" aria-live="polite">
          <p className="whitespace-pre-wrap">{answer.answer}</p>
          <p className="mt-2 text-[10px] text-[#64748B]">
            Intent: {answer.intent || 'general'}
            {answer.generated_at ? ` · Data generated ${formatTimestamp(answer.generated_at)}` : ''}
            {answer.data_status ? ` · Data status: ${answer.data_status}` : ''}
            {answer.grounded === false ? ' · Not answerable from current authorised data' : ''}
          </p>
          {Array.isArray(answer.data_gaps) && answer.data_gaps.length > 0 && (
            <details className="mt-1 text-[10px] text-[#64748B]">
              <summary className="cursor-pointer">Data gaps</summary>
              <ul className="mt-1 list-disc pl-4">
                {answer.data_gaps.map((gap, index) => (
                  <li key={`chat-gap-${index}`}>{gap}</li>
                ))}
              </ul>
            </details>
          )}
          <p className="mt-1 text-[10px] text-[#64748B]">{answer.disclaimer}</p>
        </div>
      )}
    </section>
  );
}
