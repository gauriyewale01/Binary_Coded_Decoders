import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Siren, Phone, MapPin, CheckCircle2, WifiOff } from 'lucide-react';
import { PageTitle, EmptyState, Spinner } from '@/components/common/Feedback';
import { Alert } from '@/components/common/Alert';
import { Button } from '@/components/ui/button';
import { ReportList } from '@/components/dashboard/ReportList';
import { useAuth } from '@/context/AuthContext';
import { useLanguage } from '@/context/LanguageContext';
import { useMyIncidents } from '@/hooks/useIncidents';
import { incidentService } from '@/services/incidentService';
import { EMERGENCY_NUMBER } from '@/utils/constants';

export default function EmergencySos() {
  const { user } = useAuth();
  const { t } = useLanguage();
  const { mine, loading, reload } = useMyIncidents(user);
  const [description, setDescription] = useState('');
  const [emergencyType, setEmergencyType] = useState('flood');
  const [coords, setCoords] = useState(null);
  const [locStatus, setLocStatus] = useState('idle'); // idle | detecting | ok | denied | unavailable
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(null);
  const [offlinePending, setOfflinePending] = useState(false);

  const sosHistory = mine.filter(
    (i) => i.severity === 'critical' || String(i.description || '').toLowerCase().includes('sos')
  );

  const detectLocation = () => {
    setError('');
    if (!navigator.geolocation) {
      setLocStatus('unavailable');
      return;
    }
    setLocStatus('detecting');
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setCoords({ latitude: p.coords.latitude, longitude: p.coords.longitude });
        setLocStatus('ok');
      },
      (err) => {
        setLocStatus(err.code === 1 ? 'denied' : 'unavailable');
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setOfflinePending(false);
    setSent(null);

    if (!navigator.onLine) {
      setOfflinePending(true);
      return;
    }

    const doSend = async (latitude, longitude) => {
      try {
        const incident = await incidentService.create(
          {
            hazard_type: emergencyType,
            category: emergencyType,
            severity: 'critical',
            description:
              description.trim() ||
              'SOS alert: citizen requests urgent assistance. Details not provided.',
            latitude,
            longitude,
          },
          { reporterId: user?.id }
        );
        setSent(incident);
        setDescription('');
        reload();
      } catch (err) {
        setError(err.message || 'SOS submission failed.');
      } finally {
        setBusy(false);
      }
    };

    setBusy(true);
    if (coords) {
      await doSend(coords.latitude, coords.longitude);
      return;
    }
    if (!navigator.geolocation) {
      setBusy(false);
      setLocStatus('unavailable');
      setError('Location unavailable. Please use the Report Emergency page to pick a location on the map.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (p) => {
        setCoords({ latitude: p.coords.latitude, longitude: p.coords.longitude });
        setLocStatus('ok');
        await doSend(p.coords.latitude, p.coords.longitude);
      },
      (err) => {
        setBusy(false);
        setLocStatus(err.code === 1 ? 'denied' : 'unavailable');
        setError(
          err.code === 1
            ? 'Location permission denied. Enable location access to submit SOS.'
            : 'Could not detect GPS location. Try again or use Report Emergency.'
        );
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  return (
    <div className="space-y-6">
      <PageTitle title={t('navSos')}>
        <a href={`tel:${EMERGENCY_NUMBER}`}>
          <Button variant="outline">
            <Phone className="h-4 w-4" aria-hidden="true" />
            Call {EMERGENCY_NUMBER}
          </Button>
        </a>
      </PageTitle>

      <Alert variant="warning" title={`Immediate danger? Call ${EMERGENCY_NUMBER} directly`}>
        Submitting an SOS sends a critical request to the AEGIS workflow, but does not automatically dial phone emergency services.
      </Alert>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <form onSubmit={handleSubmit} className="citizen-section-card space-y-5 p-6">
          <div className="flex flex-col items-center rounded-xl bg-red-50/70 p-6 text-center">
            <button
              type="submit"
              disabled={busy}
              className="group relative flex h-32 w-32 flex-col items-center justify-center rounded-full bg-[#DC2626] text-white shadow-[0_0_0_8px_rgba(220,38,38,0.2)] transition hover:scale-[1.03] hover:bg-red-700 disabled:opacity-60"
            >
              <span className="absolute inset-0 animate-ping rounded-full bg-[#DC2626]/30" aria-hidden="true" />
              <Siren className="relative h-9 w-9" aria-hidden="true" />
              <span className="relative mt-1 text-lg font-extrabold tracking-wider">
                {busy ? '…' : 'SOS'}
              </span>
            </button>
            <p className="mt-4 text-sm font-bold text-[#10243A]">{t('sosLabel')}</p>
            <p className="mt-1 max-w-xs text-xs text-[#64748B]">{t('sosSubtext')}</p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] p-3 text-xs">
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-[#0D9488]" aria-hidden="true" />
              {locStatus === 'ok' && coords ? (
                <span className="font-semibold text-emerald-700">
                  Location detected: {coords.latitude.toFixed(4)}, {coords.longitude.toFixed(4)}
                </span>
              ) : locStatus === 'detecting' ? (
                <span className="text-[#64748B]">Detecting location…</span>
              ) : locStatus === 'denied' ? (
                <span className="font-semibold text-red-700">Location permission denied</span>
              ) : (
                <span className="text-[#64748B]">Location not captured yet</span>
              )}
            </div>
            <Button type="button" size="sm" variant="outline" onClick={detectLocation}>
              Detect GPS
            </Button>
          </div>

          <div>
            <label htmlFor="page-sos-type" className="mb-1.5 block text-sm font-semibold text-[#172B4D]">Emergency type</label>
            <select id="page-sos-type" value={emergencyType} onChange={(e) => setEmergencyType(e.target.value)} className="w-full rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-sm focus:border-[#DC2626] focus:outline-none">
              <option value="flood">Flood / rising water</option>
              <option value="fire">Fire / smoke</option>
              <option value="medical">Medical emergency / injury</option>
              <option value="earthquake">Earthquake / building collapse</option>
              <option value="road accident">Road accident</option>
              <option value="security threat">Security threat / violence</option>
              <option value="other">Other emergency</option>
            </select>
          </div>
          <div>
            <label htmlFor="page-sos-desc" className="mb-1.5 block text-sm font-semibold text-[#172B4D]">
              Emergency Description (optional)
            </label>
            <textarea
              id="page-sos-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe the immediate emergency, injuries, or number of people affected…"
              className="w-full rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-sm focus:border-[#DC2626] focus:outline-none"
            />
          </div>

          {offlinePending && (
            <Alert variant="warning" title="Offline — SOS pending">
              <span className="inline-flex items-center gap-1.5">
                <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('sosOfflineMsg')}
              </span>
            </Alert>
          )}
          {error && <Alert variant="error" title="SOS not sent">{error}</Alert>}
          {sent && (
            <Alert variant="success" title={`SOS submitted — Reference ID: ${sent.incident_id}`}>
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                Your SOS request was confirmed by the backend and linked with your location.
              </span>
            </Alert>
          )}
          {sent?.ai_guidance && (
            <section className="rounded-xl border border-teal-200 bg-teal-50 p-4" aria-live="polite">
              <h3 className="font-bold text-teal-950">{sent.ai_guidance.title || 'Immediate safety guidance'}</h3>
              <p className="mt-1 text-sm text-teal-900">{sent.ai_guidance.message}</p>
              {!!sent.ai_guidance.actions?.length && <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-teal-950">{sent.ai_guidance.actions.map((item,i)=><li key={i}>{item}</li>)}</ul>}
              {!!sent.ai_guidance.precautions?.length && <p className="mt-2 text-xs text-teal-900"><b>Precautions:</b> {sent.ai_guidance.precautions.join(' ')}</p>}
            </section>
          )}

          <Button type="submit" variant="danger" size="lg" className="w-full" loading={busy}>
            <Siren className="h-5 w-5" aria-hidden="true" />
            {busy ? 'Submitting SOS…' : 'Submit Emergency SOS'}
          </Button>
        </form>

        <section className="citizen-section-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
            <h2 className="panel-title">Previous SOS Requests</h2>
            <Link to="/citizen/history" className="text-xs font-semibold text-[#0D9488] hover:underline">
              All requests
            </Link>
          </div>
          {!user ? (
            <EmptyState title="Sign in to view SOS history">
              Previous SOS requests linked to your account will appear here once you sign in.
            </EmptyState>
          ) : loading ? (
            <div className="p-4"><Spinner label="Loading SOS history…" /></div>
          ) : sosHistory.length ? (
            <ReportList incidents={sosHistory} />
          ) : (
            <EmptyState title="No previous SOS requests">
              Any SOS requests submitted under your account will appear here with their live status.
            </EmptyState>
          )}
        </section>
      </div>
    </div>
  );
}
