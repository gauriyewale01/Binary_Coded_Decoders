const LEGACY_KEYS = ['aegis.demo.incidents', 'aegis.demo.users', 'aegis.demo.verificationRequests', 'aegis.myIncidentIds'];
export function clearLegacyDemoData() {
  try {
    LEGACY_KEYS.forEach((key) => localStorage.removeItem(key));
    const previous = JSON.parse(localStorage.getItem('aegis.session') || 'null');
    if (previous?.demo) localStorage.removeItem('aegis.session');
  } catch { /* storage may be unavailable */ }
}
