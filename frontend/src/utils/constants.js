import { Waves, Flame, Mountain, Activity, CloudLightning, HelpCircle } from 'lucide-react';

export const HAZARDS = [
  { value: 'flood', label: 'Flood', icon: Waves },
  { value: 'fire', label: 'Fire', icon: Flame },
  { value: 'landslide', label: 'Landslide', icon: Mountain },
  { value: 'earthquake', label: 'Earthquake', icon: Activity },
  { value: 'storm', label: 'Storm', icon: CloudLightning },
  { value: 'other', label: 'Other', icon: HelpCircle },
];

export const SEVERITIES = [
  { value: 'low', label: 'Low', hint: 'No immediate danger', color: '#2F6FDE', badge: 'bg-blue-50 text-blue-800 border-blue-200' },
  { value: 'medium', label: 'Medium', hint: 'Property at risk', color: '#B7791F', badge: 'bg-amber-50 text-amber-900 border-amber-300' },
  { value: 'high', label: 'High', hint: 'People may be in danger', color: '#D9480F', badge: 'bg-orange-50 text-orange-900 border-orange-300' },
  { value: 'critical', label: 'Critical', hint: 'Life-threatening now', color: '#C92A2A', badge: 'bg-red-50 text-red-800 border-red-300' },
];

export const STATUSES = [
  { value: 'reported', label: 'Reported', badge: 'bg-slate-100 text-slate-800 border-slate-300' },
  { value: 'under_review', label: 'Under Review', badge: 'bg-blue-50 text-blue-800 border-blue-200' },
  { value: 'response_assigned', label: 'Response Assigned', badge: 'bg-orange-50 text-orange-900 border-orange-300' },
  { value: 'resolved', label: 'Resolved', badge: 'bg-green-50 text-green-800 border-green-300' },
];

export const hazardMeta = (v) => HAZARDS.find((h) => h.value === v) || HAZARDS[5];
export const severityMeta = (v) => SEVERITIES.find((s) => s.value === v) || SEVERITIES[0];

// Accepts "Under Review", "under-review", "response_assigned" etc.
export const normalizeStatus = (v) => String(v || 'reported').trim().toLowerCase().replace(/[\s-]+/g, '_');
export const statusMeta = (v) => {
  const n = normalizeStatus(v);
  return STATUSES.find((s) => s.value === n) || { value: n, label: n.replace(/_/g, ' '), badge: STATUSES[0].badge };
};

export const EMERGENCY_NUMBER = '112';
