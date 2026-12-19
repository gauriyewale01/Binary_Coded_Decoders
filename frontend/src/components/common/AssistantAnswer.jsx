import { AlertTriangle, ListChecks } from 'lucide-react';

/**
 * Renders a structured assistant reply (title, summary, numbered steps,
 * sections, warnings and follow-up prompt chips). Falls back to plain text.
 */
export default function AssistantAnswer({ message, onPrompt, compact = false }) {
  const structured = message?.structured;
  const content = message?.content || message?.text || message?.answer || '';
  const prompts = message?.suggested_prompts || structured?.next_questions || [];
  const steps = structured?.steps || [];
  const sections = structured?.sections || [];
  const doNot = structured?.do_not || [];
  const hasStructure = structured && (structured.title || steps.length || sections.length || doNot.length);

  if (!hasStructure) {
    return (
      <div className="space-y-2">
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{content}</p>
        {prompts.length > 0 && onPrompt && (
          <PromptChips prompts={prompts} onPrompt={onPrompt} />
        )}
      </div>
    );
  }

  return (
    <div className="space-y-3 text-sm leading-relaxed">
      {structured.title && (
        <p className={`font-bold text-[#10243A] ${compact ? 'text-sm' : 'text-base'}`}>{structured.title}</p>
      )}
      {structured.summary && <p className="text-slate-700">{structured.summary}</p>}

      {steps.length > 0 && (
        <ol className="space-y-1.5">
          {steps.map((step, index) => (
            <li key={index} className="flex gap-2">
              <span className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#0D9488] text-[11px] font-bold text-white">
                {index + 1}
              </span>
              <span className="text-slate-800">{step}</span>
            </li>
          ))}
        </ol>
      )}

      {sections.map((section, index) => (
        <div key={index} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
          {section.heading && (
            <p className="mb-1 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-[#10243A]">
              <ListChecks className="h-3.5 w-3.5 text-[#0D9488]" aria-hidden="true" />
              {section.heading}
            </p>
          )}
          <ul className="space-y-1">
            {(section.items || []).map((item, i) => (
              <li key={i} className="flex gap-1.5 text-slate-700">
                <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-slate-400" aria-hidden="true" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}

      {doNot.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-2.5">
          <p className="mb-1 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-amber-900">
            <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            Do not
          </p>
          <ul className="space-y-1">
            {doNot.map((item, i) => (
              <li key={i} className="flex gap-1.5 text-amber-950">
                <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-amber-500" aria-hidden="true" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {prompts.length > 0 && onPrompt && (
        <PromptChips prompts={prompts} onPrompt={onPrompt} />
      )}
    </div>
  );
}

export function PromptChips({ prompts, onPrompt, dark = false }) {
  if (!Array.isArray(prompts) || prompts.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1.5 pt-1">
      {prompts.map((prompt) => (
        <button
          key={prompt}
          type="button"
          onClick={() => onPrompt(prompt)}
          className={`rounded-full border px-2.5 py-1 text-left text-[11px] font-medium transition ${
            dark
              ? 'border-white/25 bg-white/10 text-white hover:bg-white/20'
              : 'border-slate-300 bg-white text-slate-700 hover:border-[#0D9488] hover:text-[#0D9488]'
          }`}
        >
          {prompt}
        </button>
      ))}
    </div>
  );
}
