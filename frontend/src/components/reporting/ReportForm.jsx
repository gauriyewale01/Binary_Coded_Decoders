import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle2, ImagePlus, LocateFixed, Send, X, Copy } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Field, Input, Textarea } from '@/components/ui/field';
import { Alert } from '@/components/common/Alert';
import { SeverityBadge, HazardLabel } from '@/components/common/badges';
import { IncidentMap } from '@/components/map/IncidentMap';
import { HAZARDS, SEVERITIES, EMERGENCY_NUMBER } from '@/utils/constants';
import { isValidLat, isValidLng, formatCoord, formatDateTime } from '@/utils/format';
import { incidentService } from '@/services/incidentService';
import { config } from '@/services/config';
import { useAuth } from '@/context/AuthContext';
import { cn } from '@/utils/cn';

const MAX_IMAGE_MB = 5;
const empty = { hazard_type: '', severity: '', description: '', latitude: '', longitude: '' };

function validate(v) {
  const e = {};
  if (!v.hazard_type) e.hazard_type = 'Select the type of hazard.';
  if (!v.severity) e.severity = 'Select how severe the situation is.';
  if (v.description.trim().length < 10) e.description = 'Describe what is happening in at least 10 characters.';
  if (v.description.length > 1000) e.description = 'Keep the description under 1000 characters.';
  const lat = parseFloat(v.latitude); const lng = parseFloat(v.longitude);
  if (v.latitude === '' || !isValidLat(lat)) e.latitude = 'Enter a latitude between -90 and 90, or pick a point on the map.';
  if (v.longitude === '' || !isValidLng(lng)) e.longitude = 'Enter a longitude between -180 and 180, or pick a point on the map.';
  return e;
}

export function ReportForm() {
  const { user } = useAuth();
  const [values, setValues] = useState(empty);
  const [errors, setErrors] = useState({});
  const [touchedSubmit, setTouchedSubmit] = useState(false);
  const [image, setImage] = useState(null);
  const [imageUrl, setImageUrl] = useState('');
  const [imageError, setImageError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [result, setResult] = useState(null);
  const [geoBusy, setGeoBusy] = useState(false);
  const [geoMsg, setGeoMsg] = useState('');
  const [copied, setCopied] = useState(false);
  const summaryRef = useRef(null);
  const fileRef = useRef(null);

  useEffect(() => () => { if (imageUrl) URL.revokeObjectURL(imageUrl); }, [imageUrl]);

  const set = (name, value) => {
    setValues((prev) => {
      const next = { ...prev, [name]: value };
      if (touchedSubmit) setErrors(validate(next));
      return next;
    });
  };

  const setLocation = (lat, lng) => {
    setValues((prev) => {
      const next = { ...prev, latitude: lat.toFixed(6), longitude: lng.toFixed(6) };
      if (touchedSubmit) setErrors(validate(next));
      return next;
    });
  };

  const lat = parseFloat(values.latitude); const lng = parseFloat(values.longitude);
  const picked = isValidLat(lat) && isValidLng(lng) && values.latitude !== '' && values.longitude !== '' ? { lat, lng } : null;

  const useMyLocation = () => {
    setGeoMsg('');
    if (!navigator.geolocation) { setGeoMsg('Location is not supported by this browser. Pick a point on the map instead.'); return; }
    setGeoBusy(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setLocation(p.coords.latitude, p.coords.longitude); setGeoBusy(false); },
      (err) => { setGeoBusy(false); setGeoMsg(err.code === 1 ? 'Location permission was denied. Pick a point on the map or enter coordinates.' : 'Could not determine your location. Pick a point on the map instead.'); },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const onFile = (e) => {
    const f = e.target.files?.[0];
    setImageError('');
    if (!f) return;
    if (!f.type.startsWith('image/')) { setImageError('Please choose an image file (JPG, PNG, WebP).'); e.target.value = ''; return; }
    if (f.size > MAX_IMAGE_MB * 1024 * 1024) { setImageError(`Image is too large. Maximum size is ${MAX_IMAGE_MB} MB.`); e.target.value = ''; return; }
    setImage(f);
    setImageUrl(URL.createObjectURL(f));
  };
  const removeImage = () => { setImage(null); setImageUrl(''); setImageError(''); if (fileRef.current) fileRef.current.value = ''; };

  const onSubmit = async (e) => {
    e.preventDefault();
    setTouchedSubmit(true);
    setSubmitError('');
    const errs = validate(values);
    setErrors(errs);
    if (Object.keys(errs).length) { setTimeout(() => summaryRef.current?.focus(), 0); return; }

    setSubmitting(true);
    try {
      const incident = await incidentService.create({
        hazard_type: values.hazard_type,
        severity: values.severity,
        description: values.description.trim(),
        latitude: parseFloat(values.latitude),
        longitude: parseFloat(values.longitude),
      }, { reporterId: user?.id });
      let imageNote = '';
      if (image) {
        if (config.imageUpload) {
          try { await incidentService.uploadImage(incident.incident_id, image); imageNote = 'Photo uploaded.'; }
          catch (err) { imageNote = `The report was saved, but the photo could not be uploaded: ${err.message}`; }
        } else {
          imageNote = 'Photo upload is not enabled on this server, so your photo was not sent. Keep it available for responders.';
        }
      }
      setResult({ incident, imageNote });
    } catch (err) {
      setSubmitError(err.message || 'The report could not be submitted.');
    } finally {
      setSubmitting(false);
    }
  };

  const copyId = async () => {
    try { await navigator.clipboard.writeText(result.incident.incident_id); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* clipboard unavailable */ }
  };

  const reset = () => { setValues(empty); setErrors({}); setTouchedSubmit(false); removeImage(); setResult(null); setSubmitError(''); };

  if (result) {
    const i = result.incident;
    return (
      <div className="panel mx-auto max-w-2xl p-6" aria-live="polite">
        <div className="flex items-center gap-3 text-green-800">
          <CheckCircle2 className="h-8 w-8" aria-hidden="true" />
          <h2 className="text-xl font-bold">Report received by AEGIS</h2>
        </div>
        <div className="mt-5 rounded-md border border-navy-200 bg-navy-50 p-4">
          <p className="text-sm text-slate-700">Your incident ID</p>
          <div className="mt-1 flex flex-wrap items-center gap-3">
            <p className="font-mono text-2xl font-bold text-navy-900" data-testid="incident-id">{i.incident_id}</p>
            <Button variant="outline" size="sm" onClick={copyId}><Copy className="h-4 w-4" />{copied ? 'Copied' : 'Copy ID'}</Button>
          </div>
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <div><dt className="text-slate-600">Hazard</dt><dd><HazardLabel value={i.hazard_type} /></dd></div>
          <div><dt className="text-slate-600">Severity</dt><dd className="mt-0.5"><SeverityBadge value={i.severity} /></dd></div>
          <div><dt className="text-slate-600">Location</dt><dd className="font-medium">{formatCoord(i.latitude)}, {formatCoord(i.longitude)}</dd></div>
          <div><dt className="text-slate-600">Submitted</dt><dd className="font-medium">{formatDateTime(i.created_at)}</dd></div>
        </dl>
        {result.imageNote && <Alert variant="info" className="mt-4">{result.imageNote}</Alert>}
        <Alert variant="warning" className="mt-4" title={`If life is in danger, call ${EMERGENCY_NUMBER} now`}>
          AEGIS reports are reviewed by emergency departments but are not a substitute for calling emergency services.
        </Alert>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link to="/citizen/history"><Button>View in my reports</Button></Link>
          <Button variant="outline" onClick={reset}>Report another incident</Button>
        </div>
      </div>
    );
  }

  const errorList = Object.values(errors);
  return (
    <form onSubmit={onSubmit} noValidate className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="panel space-y-6 p-5">
        <Alert variant="warning" title={`In immediate danger? Call ${EMERGENCY_NUMBER} first.`}>Then use this form so responders can see the incident.</Alert>

        {errorList.length > 0 && (
          <div ref={summaryRef} tabIndex={-1} role="alert" className="rounded-md border border-red-300 bg-red-50 p-3.5 text-sm text-red-900">
            <p className="font-semibold">Please fix {errorList.length} {errorList.length === 1 ? 'problem' : 'problems'} before submitting:</p>
            <ul className="mt-1 list-disc pl-5">{errorList.map((m) => <li key={m}>{m}</li>)}</ul>
          </div>
        )}
        {submitError && <Alert variant="error" title="Report not submitted">{submitError} Your information is still in the form; you can try again.</Alert>}

        <fieldset aria-describedby="hazard-err">
          <legend className="mb-1.5 text-sm font-semibold">Hazard type<span className="ml-1 text-alert-red" aria-hidden="true">*</span><span className="sr-only"> (required)</span></legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {HAZARDS.map((h) => {
              const Icon = h.icon; const on = values.hazard_type === h.value;
              return (
                <label key={h.value} className={cn('flex h-14 cursor-pointer items-center gap-2 rounded-md border px-3 text-sm font-semibold has-[:focus-visible]:outline has-[:focus-visible]:outline-[3px] has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[#2F6FDE]', on ? 'border-navy-700 bg-navy-800 text-white' : 'border-navy-200 bg-white hover:bg-navy-50')}>
                  <input type="radio" name="hazard_type" value={h.value} checked={on} onChange={() => set('hazard_type', h.value)} className="sr-only" />
                  <Icon className="h-5 w-5" aria-hidden="true" />{h.label}
                </label>
              );
            })}
          </div>
          {errors.hazard_type && <p id="hazard-err" role="alert" className="mt-1.5 text-sm font-medium text-alert-red">{errors.hazard_type}</p>}
        </fieldset>

        <fieldset>
          <legend className="mb-1.5 text-sm font-semibold">Severity<span className="ml-1 text-alert-red" aria-hidden="true">*</span><span className="sr-only"> (required)</span></legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {SEVERITIES.map((s) => {
              const on = values.severity === s.value;
              return (
                <label key={s.value} className={cn('flex min-h-[3.5rem] cursor-pointer items-center gap-3 rounded-md border px-3 py-2 has-[:focus-visible]:outline has-[:focus-visible]:outline-[3px] has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-[#2F6FDE]', on ? 'border-2 bg-white' : 'border-navy-200 bg-white hover:bg-navy-50')} style={on ? { borderColor: s.color } : undefined}>
                  <input type="radio" name="severity" value={s.value} checked={on} onChange={() => set('severity', s.value)} className="sr-only" />
                  <span className="h-3.5 w-3.5 shrink-0 rounded-full" style={{ background: s.color }} aria-hidden="true" />
                  <span><span className="block text-sm font-semibold">{s.label}</span><span className="block text-xs text-slate-600">{s.hint}</span></span>
                </label>
              );
            })}
          </div>
          {errors.severity && <p role="alert" className="mt-1.5 text-sm font-medium text-alert-red">{errors.severity}</p>}
        </fieldset>

        <Field label="Incident description" required error={errors.description} hint={`${values.description.length}/1000 characters. Say what is happening, who is affected, and any hazards nearby.`}>
          {(p) => <Textarea {...p} value={values.description} maxLength={1000} onChange={(e) => set('description', e.target.value)} placeholder="Example: Water is entering houses on the main lane and is knee-deep." />}
        </Field>

        <div>
          <p className="mb-1.5 text-sm font-semibold">Photo <span className="font-normal text-slate-600">(optional)</span></p>
          {!image ? (
            <>
              <input ref={fileRef} id="photo" type="file" accept="image/*" onChange={onFile} className="sr-only" aria-describedby="photo-hint" />
              <label htmlFor="photo" className="inline-flex h-11 cursor-pointer items-center gap-2 rounded-md border border-navy-300 bg-white px-4 text-[15px] font-semibold text-navy-800 hover:bg-navy-50 has-[:focus-visible]:outline-[3px]">
                <ImagePlus className="h-5 w-5" aria-hidden="true" />Attach a photo
              </label>
            </>
          ) : (
            <div className="flex items-start gap-3 rounded-md border border-navy-200 p-2.5">
              <img src={imageUrl} alt="Preview of the attached incident photo" className="h-24 w-24 rounded object-cover" />
              <div className="min-w-0 flex-1 text-sm">
                <p className="truncate font-medium">{image.name}</p>
                <p className="text-slate-600">{(image.size / 1024).toFixed(0)} KB</p>
                <Button variant="outline" size="sm" className="mt-2" onClick={removeImage}><X className="h-4 w-4" />Remove photo</Button>
              </div>
            </div>
          )}
          <p id="photo-hint" className="mt-1.5 text-sm text-slate-600">
            JPG, PNG or WebP up to {MAX_IMAGE_MB} MB. {config.imageUpload ? 'The photo is uploaded after the report is saved.' : 'Photo upload to the server is not enabled yet; the photo is previewed on your device only.'}
          </p>
          {imageError && <p role="alert" className="mt-1.5 text-sm font-medium text-alert-red">{imageError}</p>}
        </div>
      </div>

      <div className="space-y-4">
        <div className="panel p-5">
          <h2 className="panel-title">Location<span className="ml-1 text-alert-red" aria-hidden="true">*</span><span className="sr-only"> (required)</span></h2>
          <p className="mt-1 text-sm text-slate-600">Click the map, drag the pin, use your current location, or type coordinates.</p>
          <IncidentMap pickMode picked={picked} onPick={setLocation} showLegend={false} fitToIncidents={false} className="mt-3 h-72 sm:h-80" ariaLabel="Map for choosing the incident location" />
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field label="Latitude" required error={errors.latitude}>
              {(p) => <Input {...p} inputMode="decimal" value={values.latitude} onChange={(e) => set('latitude', e.target.value)} placeholder="19.9975" />}
            </Field>
            <Field label="Longitude" required error={errors.longitude}>
              {(p) => <Input {...p} inputMode="decimal" value={values.longitude} onChange={(e) => set('longitude', e.target.value)} placeholder="73.7898" />}
            </Field>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button variant="outline" onClick={useMyLocation} loading={geoBusy}><LocateFixed className="h-5 w-5" aria-hidden="true" />Use my current location</Button>
            {picked && <p className="text-sm font-medium text-green-800">Selected: {formatCoord(picked.lat)}, {formatCoord(picked.lng)}</p>}
          </div>
          {geoMsg && <Alert variant="warning" className="mt-3">{geoMsg}</Alert>}
        </div>

        <Button type="submit" size="lg" variant="emergency" className="w-full" loading={submitting}>
          {!submitting && <Send className="h-5 w-5" aria-hidden="true" />}{submitting ? 'Submitting report…' : 'Submit emergency report'}
        </Button>
        <p className="text-center text-xs text-slate-600">Your report is only confirmed once the server returns an incident ID.</p>
      </div>
    </form>
  );
}
