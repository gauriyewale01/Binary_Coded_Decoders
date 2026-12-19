import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Siren, Phone, MapPin, WifiOff, CheckCircle2 } from 'lucide-react';
import { Modal } from '@/components/common/Modal';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { incidentService } from '@/services/incidentService';
import { useAuth } from '@/context/AuthContext';
import { useLanguage } from '@/context/LanguageContext';
import { EMERGENCY_NUMBER } from '@/utils/constants';

export function SosDialog({ open, onClose }) {
  const { user } = useAuth();
  const { t } = useLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(null);
  const [offlinePending, setOfflinePending] = useState(false);
  const [description, setDescription] = useState('');
  const [coords, setCoords] = useState(null);
  const [locState, setLocState] = useState('idle'); // idle | detecting | ok | denied | unavailable

  useEffect(() => {
    if (!open) return;
    setError('');
    setOfflinePending(false);
    if (!navigator.geolocation) {
      setLocState('unavailable');
      return;
    }
    setLocState('detecting');
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setCoords({ latitude: p.coords.latitude, longitude: p.coords.longitude });
        setLocState('ok');
      },
      (err) => {
        setCoords(null);
        setLocState(err.code === 1 ? 'denied' : 'unavailable');
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  }, [open]);

  const close = () => {
    if (busy) return;
    setError('');
    setSent(null);
    setOfflinePending(false);
    setDescription('');
    onClose();
  };

  const submitWithCoords = async (latitude, longitude) => {
    if (!navigator.onLine) {
      setOfflinePending(true);
      setBusy(false);
      return;
    }
    try {
      const incident = await incidentService.create(
        {
          hazard_type: 'other',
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
    } catch (e) {
      setError(e.message || 'SOS submission failed. Please try again or call 112.');
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    setError('');
    setOfflinePending(false);
    if (coords) {
      setBusy(true);
      await submitWithCoords(coords.latitude, coords.longitude);
      return;
    }
    if (!navigator.geolocation) {
      setError('Location unavailable. Use the full report form to choose a location on the map.');
      return;
    }
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      async (p) => {
        setCoords({ latitude: p.coords.latitude, longitude: p.coords.longitude });
        setLocState('ok');
        await submitWithCoords(p.coords.latitude, p.coords.longitude);
      },
      (err) => {
        setBusy(false);
        setLocState(err.code === 1 ? 'denied' : 'unavailable');
        setError(
          err.code === 1
            ? 'Location permission is denied. Allow location access, or use the full report form.'
            : 'Location is unavailable right now. Use the full report form to pick your location.'
        );
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  return (
    <Modal
      open={open}
      onClose={close}
      title={sent ? t('sosSentTitle') : t('sosConfirmTitle')}
      labelledBy="sos-title"
    >
      {sent ? (
        <div className="space-y-4">
          <Alert variant="success" title={`Reference ID: ${sent.incident_id}`}>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              Confirmed by the AEGIS backend with your GPS coordinates.
            </span>
          </Alert>
          <Alert variant="warning" title={`Also call ${EMERGENCY_NUMBER}`}>
            AEGIS does not dial emergency services automatically.
          </Alert>
          <div className="flex flex-wrap gap-3">
            <Link to="/citizen/history" onClick={close}>
              <Button>View my requests</Button>
            </Link>
            <Button variant="outline" onClick={close}>Close</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-[#172B4D]">
            Confirming sends a <strong>critical</strong> emergency request with your available GPS location to the AEGIS response workflow.
          </p>

          <div className="rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] px-3 py-2 text-xs">
            {locState === 'detecting' && <span className="text-[#64748B]">Detecting GPS location…</span>}
            {locState === 'ok' && coords && (
              <span className="inline-flex items-center gap-1.5 font-medium text-emerald-700">
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                Location detected ({coords.latitude.toFixed(4)}, {coords.longitude.toFixed(4)})
              </span>
            )}
            {locState === 'denied' && (
              <span className="font-medium text-red-700">
                Location permission denied. Enable location access to send GPS coordinates.
              </span>
            )}
            {locState === 'unavailable' && (
              <span className="font-medium text-amber-800">
                Location unavailable. You can still use the Report Emergency page to choose a location on the map.
              </span>
            )}
          </div>

          <div>
            <label htmlFor="sos-desc" className="mb-1 block text-xs font-semibold text-[#172B4D]">
              Short emergency description (optional)
            </label>
            <textarea
              id="sos-desc"
              rows={2}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Briefly describe what happened (e.g., trapped on 2nd floor, medical emergency)…"
              className="w-full rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-sm focus:border-[#DC2626] focus:outline-none"
            />
          </div>

          {offlinePending && (
            <Alert variant="warning" title="Offline — SOS pending (NOT sent)">
              <span className="inline-flex items-center gap-1.5">
                <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
                {t('sosOfflineMsg')}
              </span>
            </Alert>
          )}

          <Alert variant="warning" title="This does not dial emergency services">
            If you are in immediate danger, call{' '}
            <a className="font-bold underline" href={`tel:${EMERGENCY_NUMBER}`}>{EMERGENCY_NUMBER}</a> now.
          </Alert>

          {error && <Alert variant="error" title="SOS not sent">{error}</Alert>}

          <div className="flex flex-wrap gap-3">
            <Button variant="danger" size="lg" onClick={send} loading={busy}>
              {!busy && <Siren className="h-5 w-5" aria-hidden="true" />}
              {busy ? 'Sending SOS…' : 'Confirm & Send SOS'}
            </Button>
            <a href={`tel:${EMERGENCY_NUMBER}`}>
              <Button variant="outline" size="lg">
                <Phone className="h-5 w-5" aria-hidden="true" />
                Call {EMERGENCY_NUMBER}
              </Button>
            </a>
            <Button variant="ghost" size="lg" onClick={close} disabled={busy}>Cancel</Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
