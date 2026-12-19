import { useState } from 'react';
import { PageTitle } from '@/components/common/Feedback';
import { SheltersPanel, ContactsPanel, AnnouncementsPanel } from '@/components/dashboard/AssistancePanels';
import { SAFETY_GUIDANCE } from '@/data/safety';
import { cn } from '@/utils/cn';

export function SafetyTabs() {
  const keys = Object.keys(SAFETY_GUIDANCE);
  const [active, setActive] = useState(keys[0]);
  const g = SAFETY_GUIDANCE[active];
  return (
    <div className="panel p-5">
      <div role="tablist" aria-label="Hazard safety guidance" className="flex flex-wrap gap-2">
        {keys.map((k) => (
          <button key={k} role="tab" id={`tab-${k}`} aria-selected={active === k} aria-controls="safety-panel" type="button" onClick={() => setActive(k)}
            className={cn('h-10 rounded-md border px-4 text-sm font-semibold', active === k ? 'border-navy-800 bg-navy-800 text-white' : 'border-navy-200 bg-white text-navy-800 hover:bg-navy-50')}>{SAFETY_GUIDANCE[k].label}</button>
        ))}
      </div>
      <div role="tabpanel" id="safety-panel" aria-labelledby={`tab-${active}`} className="mt-4">
        <ul className="list-disc space-y-2 pl-5 text-[15px]">{g.steps.map((s) => <li key={s}>{s}</li>)}</ul>
        <p className="mt-4 text-xs text-slate-600">General guidance only. Always follow instructions from local authorities.</p>
      </div>
    </div>
  );
}

export default function Assistance() {
  return (
    <>
      <PageTitle title="Emergency assistance" />
      <div className="grid gap-6 lg:grid-cols-2">
        <ContactsPanel />
        <SheltersPanel />
      </div>
      <h2 className="mb-3 mt-8 text-lg font-bold">What to do during a hazard</h2>
      <SafetyTabs />
      <div className="mt-6"><AnnouncementsPanel /></div>
    </>
  );
}
