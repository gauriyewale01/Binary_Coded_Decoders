export const VERIFICATION_LABELS = Object.freeze({
  reported: 'Reported',
  reported_information: 'Reported',
  ai_detected: 'AI-detected',
  ai_generated_observation: 'AI-detected',
  satellite_estimated: 'Satellite estimate (not ground truth)',
  officially_confirmed: 'Officially confirmed',
  officially_verified: 'Officially confirmed',
  field_verified: 'Field verified',
});

export function verificationLabel(basis) {
  return VERIFICATION_LABELS[basis] || 'Unverified / source unknown';
}

export function formatTimestamp(value) {
  if (!value || typeof value !== 'string') return 'timestamp unavailable';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return `${value} (unparsed)`;
  return parsed.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}
