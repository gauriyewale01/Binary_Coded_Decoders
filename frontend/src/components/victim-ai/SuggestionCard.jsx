import React from "react";

const BADGE_STYLE = {
  verified: "bg-emerald-100 text-emerald-800 border-emerald-200",
  unverified: "bg-amber-100 text-amber-800 border-amber-200",
  awaiting_confirmation: "bg-slate-100 text-slate-800 border-slate-300"
};

export default function SuggestionCard({ item, labels, onMarkRead, onAskMore }) {
  const badge = BADGE_STYLE[item.verification_status] || BADGE_STYLE.awaiting_confirmation;
  return (
    <div className={`rounded-xl border p-4 shadow-sm bg-white ${item.read_status ? "opacity-75" : "border-sky-300"}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <h3 className="font-semibold text-slate-900 text-sm md:text-base">{item.title}</h3>
        <span className={`text-xs px-2 py-0.5 rounded-full border ${badge}`}>
          {item.verification_status}
        </span>
      </div>
      <p className="text-sm text-slate-700 mb-3">{item.message}</p>
      {item.recommended_actions?.length > 0 && (
        <ul className="list-disc list-inside text-xs md:text-sm text-slate-700 space-y-1 mb-3">
          {item.recommended_actions.map((a, i) => <li key={i}>{a}</li>)}
        </ul>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
        <span>{new Date(item.created_at).toLocaleString()}</span>
        <div className="flex gap-2">
          <button
            onClick={() => onAskMore(item)}
            className="px-2.5 py-1 rounded-md border border-slate-300 hover:bg-slate-50 text-slate-700"
          >
            {labels.askMore}
          </button>
          {!item.read_status && (
            <button
              onClick={() => onMarkRead(item.suggestion_id)}
              className="px-2.5 py-1 rounded-md bg-sky-600 text-white hover:bg-sky-700"
            >
              {labels.markRead}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
