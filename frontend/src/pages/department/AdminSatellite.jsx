import { useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw, Satellite, Play, AlertTriangle, Clock3, CheckCircle2, XCircle, Activity, Images } from 'lucide-react';
import { PageTitle, Spinner } from '@/components/common/Feedback';
import { Alert } from '@/components/common/Alert';
import { Button } from '@/components/ui/button';
import { request } from '@/services/api';
import { config } from '@/services/config';
import { useAuth } from '@/context/AuthContext';

const DISASTERS = [
  { value: 'flood', label: 'Flood (surface water)' },
  { value: 'wildfire', label: 'Wildfire (burn severity)' },
  { value: 'drought', label: 'Drought (vegetation stress)' },
  { value: 'landslide', label: 'Landslide (surface disturbance)' },
  { value: 'cyclone', label: 'Cyclone (water + vegetation)' },
];

const inputClass = 'w-full rounded-md border px-3 py-2 text-sm';

const SEVERITY_STYLE = {
  minimal: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  low: 'border-lime-200 bg-lime-50 text-lime-900',
  moderate: 'border-amber-200 bg-amber-50 text-amber-900',
  high: 'border-orange-200 bg-orange-50 text-orange-900',
  severe: 'border-red-200 bg-red-50 text-red-900',
  unknown: 'border-slate-200 bg-slate-50 text-slate-700',
};

function aoiSummary(job) {
  const aoi = job?.aoi_json;
  if (!aoi) return '';
  if (aoi.type === 'bbox' && aoi.bbox) return `BBox ${aoi.bbox.map((v) => Number(v).toFixed(3)).join(', ')}`;
  if (aoi.type === 'point') return `Point ${Number(aoi.lat).toFixed(4)}, ${Number(aoi.lon).toFixed(4)} · r ${aoi.radius_km} km`;
  if (aoi.type === 'polygon') return `Polygon (${(aoi.polygon || []).length} vertices)`;
  if (aoi.type === 'geojson') return 'GeoJSON area';
  return aoi.type || '';
}

function dateSummary(job) {
  const dates = job?.dates_json;
  if (!dates) return '';
  const label = job?.rolling ? 'Rolling' : 'Fixed';
  return `${label}: ${dates.before_from} → ${dates.before_to} | ${dates.after_from} → ${dates.after_to}`;
}

function SeverityCard({ severity }) {
  if (!severity) {
    return (
      <div className="panel p-4">
        <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Disaster severity</p>
        <p className="mt-1 text-sm text-slate-500">No analysed result yet. Run a satellite analysis to calculate severity.</p>
      </div>
    );
  }
  const level = severity.level || 'unknown';
  const style = SEVERITY_STYLE[level] || SEVERITY_STYLE.unknown;
  return (
    <div className={`rounded-xl border p-4 ${style}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide opacity-80">Computed disaster severity</p>
        <span className="rounded-full border border-current/20 bg-white/70 px-2.5 py-0.5 text-xs font-bold">
          {severity.label || level}
          {typeof severity.score === 'number' ? ` · score ${severity.score}/100` : ''}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-end gap-x-6 gap-y-1">
        <p className="text-lg font-extrabold capitalize">{level} severity</p>
        {severity.affected_percent !== undefined && severity.affected_percent !== null && (
          <p className="text-sm font-semibold">{Number(severity.affected_percent).toFixed(2)}% of valid pixels affected</p>
        )}
        {severity.affected_area_hectares !== undefined && severity.affected_area_hectares !== null && (
          <p className="text-sm">{Number(severity.affected_area_hectares).toLocaleString()} ha affected area</p>
        )}
      </div>
      {severity.score !== null && severity.score !== undefined && (
        <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-white/70" aria-hidden="true">
          <div className="h-full rounded-full bg-current opacity-70" style={{ width: `${Math.max(4, Math.min(100, severity.score))}%` }} />
        </div>
      )}
      {severity.basis && <p className="mt-2 text-xs leading-relaxed opacity-90">{severity.basis}</p>}
      {severity.disclaimer && <p className="mt-1 text-[11px] opacity-80">{severity.disclaimer}</p>}
    </div>
  );
}

export function AdminSatellite() {
  const { getToken } = useAuth();
  const [status, setStatus] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const [mode, setMode] = useState('auto');
  const [disasterType, setDisasterType] = useState('flood');
  const [regionName, setRegionName] = useState('');
  const [areaMode, setAreaMode] = useState('bbox');
  const [bbox, setBbox] = useState({ west: '', south: '', east: '', north: '' });
  const [point, setPoint] = useState({ lat: '', lon: '', radiusKm: '10' });
  const [dateMode, setDateMode] = useState('dates');
  const [dates, setDates] = useState({ beforeFrom: '', beforeTo: '', afterFrom: '', afterTo: '' });
  const [rolling, setRolling] = useState({ recentDays: '7', baselineDays: '21', gapDays: '2' });
  const defaultsApplied = useRef(false);

  const [imagery, setImagery] = useState({ before: '', after: '', changeMap: '' });
  const [imageryError, setImageryError] = useState('');
  const [imageryLoading, setImageryLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [s, j] = await Promise.all([
        request('/api/v1/satellite/status'),
        request('/api/v1/satellite/analyses'),
      ]);
      setStatus(s.data);
      setJobs(j.data.jobs || []);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!status || defaultsApplied.current) return;
    defaultsApplied.current = true;
    const d = status.defaults || {};
    if (d.disaster_type) setDisasterType(d.disaster_type);
    if (d.region_name) setRegionName(d.region_name);
    if (d.rolling_default) setDateMode('rolling');
    setRolling((prev) => ({
      recentDays: d.recent_days ? String(d.recent_days) : prev.recentDays,
      baselineDays: d.baseline_days ? String(d.baseline_days) : prev.baselineDays,
      gapDays: d.gap_days !== undefined ? String(d.gap_days) : prev.gapDays,
    }));
  }, [status]);

  useEffect(() => {
    if (!jobs.some((j) => j.status === 'running' || j.status === 'queued')) return undefined;
    const timer = setInterval(load, 8000);
    return () => clearInterval(timer);
  }, [jobs, load]);

  const latestRun = status?.latest_run;
  const severity = status?.severity || latestRun?.severity || null;
  const stamp = latestRun?.finished_at || '';
  const previewAvailable = Boolean(status?.before_preview_available && status?.after_preview_available);
  const mapAvailable = Boolean(status?.latest_map_available);

  // Satellite imagery endpoints require the bearer token, so load them as blobs
  // instead of using a bare <img src> (which would receive 401 and show broken images).
  useEffect(() => {
    let cancelled = false;
    const urls = [];
    const loadImagery = async () => {
      if (!mapAvailable && !previewAvailable) {
        setImagery({ before: '', after: '', changeMap: '' });
        setImageryError('');
        return;
      }
      setImageryLoading(true);
      setImageryError('');
      try {
        const token = await getToken();
        const headers = token ? { Authorization: `Bearer ${token}` } : {};
        const fetchAsset = async (asset) => {
          const res = await fetch(`${config.apiBaseUrl}/api/v1/satellite/imagery/${asset}${stamp ? `?t=${encodeURIComponent(stamp)}` : ''}`, { headers });
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          urls.push(url);
          return url;
        };
        const next = { before: '', after: '', changeMap: '' };
        if (previewAvailable) {
          next.before = await fetchAsset('before_preview.png');
          next.after = await fetchAsset('after_preview.png');
        }
        if (mapAvailable) next.changeMap = await fetchAsset('change_map.png');
        if (!cancelled) setImagery(next);
      } catch (e) {
        if (!cancelled) setImageryError(`Could not load satellite imagery (${e.message}). Try refreshing.`);
      } finally {
        if (!cancelled) setImageryLoading(false);
      }
    };
    loadImagery();
    return () => {
      cancelled = true;
      urls.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [getToken, mapAvailable, previewAvailable, stamp]);

  const buildPayload = () => {
    const num = (value, label) => {
      const parsed = Number(value);
      if (value === '' || !Number.isFinite(parsed)) throw new Error(`${label} must be a number.`);
      return parsed;
    };
    const aoi = areaMode === 'bbox'
      ? { type: 'bbox', bbox: [num(bbox.west, 'West'), num(bbox.south, 'South'), num(bbox.east, 'East'), num(bbox.north, 'North')] }
      : { type: 'point', lat: num(point.lat, 'Latitude'), lon: num(point.lon, 'Longitude'), radius_km: num(point.radiusKm, 'Radius') };
    const payload = { mode, disaster_type: disasterType, aoi };
    if (regionName.trim()) payload.region_name = regionName.trim();
    if (dateMode === 'dates') {
      if (!dates.beforeFrom || !dates.beforeTo || !dates.afterFrom || !dates.afterTo) {
        throw new Error('Enter all four before/after dates, or choose recent (rolling).');
      }
      payload.dates = {
        before_from: dates.beforeFrom,
        before_to: dates.beforeTo,
        after_from: dates.afterFrom,
        after_to: dates.afterTo,
      };
    } else {
      payload.rolling = {
        recent_days: num(rolling.recentDays, 'Recent days'),
        baseline_days: num(rolling.baselineDays, 'Baseline days'),
        gap_days: num(rolling.gapDays, 'Gap days'),
      };
    }
    return payload;
  };

  const run = async () => {
    setBusy(true);
    setError('');
    try {
      const payload = buildPayload();
      await request('/api/v1/satellite/analyses', { method: 'POST', body: payload });
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const hasActive = jobs.some((j) => j.status === 'running' || j.status === 'queued');
  const acq = status?.acquisition_dates || latestRun?.acquisition_dates || {};
  const analysis = status?.analysis || latestRun?.result || null;

  return <div className="space-y-4">
    <PageTitle title="Satellite Monitoring"><Button variant="outline" onClick={load} loading={loading}><RefreshCw className="h-4 w-4" />Refresh</Button></PageTitle>
    {error && <Alert variant="error" title="Satellite service">{error}</Alert>}
    <Alert variant="warning" title="Preliminary remote-sensing observations">Satellite change indicators are not official confirmed boundaries. Validate with field teams and authorized agencies before operational decisions.</Alert>
    <div className="grid gap-4 md:grid-cols-3">
      <div className="panel p-4"><p className="text-xs text-slate-500">Engine</p><p className="mt-1 font-bold">{status?.engine_available ? 'Available' : 'Not found'}</p></div>
      <div className="panel p-4"><p className="text-xs text-slate-500">Copernicus credentials</p><p className="mt-1 font-bold">{status?.configured ? 'Configured' : 'Setup required'}</p></div>
      <div className="panel p-4"><p className="text-xs text-slate-500">Latest live run</p><p className="mt-1 font-bold">{latestRun ? `${latestRun.sensor_used || 'satellite'} · ${latestRun.disaster_type || 'flood'} · ${latestRun.region_name || 'AOI'}` : 'No live run yet'}</p></div>
    </div>

    {/* Severity computed from the analysis results */}
    <SeverityCard severity={severity} />
    {analysis && (
      <div className="panel grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        <div><p className="text-xs text-slate-500">Disaster / sensor</p><p className="mt-1 text-sm font-semibold capitalize">{latestRun?.disaster_type || '—'} · {latestRun?.sensor_used || '—'}</p></div>
        <div><p className="text-xs text-slate-500">Valid pixel coverage</p><p className="mt-1 text-sm font-semibold">{analysis.valid_common_percentage !== undefined ? `${analysis.valid_common_percentage}%` : '—'}</p></div>
        <div><p className="text-xs text-slate-500">Affected pixels</p><p className="mt-1 text-sm font-semibold">{severity?.affected_pixels !== undefined && severity?.affected_pixels !== null ? Number(severity.affected_pixels).toLocaleString() : '—'}</p></div>
        <div><p className="text-xs text-slate-500">Method</p><p className="mt-1 text-xs text-slate-700">{analysis.method || severity?.method || '—'}</p></div>
      </div>
    )}

    {/* Before / after disaster comparison */}
    <div className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-bold text-[#10243A]"><Images className="h-5 w-5 text-[#0D9488]" />Pre- and post-disaster comparison</h2>
        {latestRun?.region_name && <span className="text-xs text-slate-500">{latestRun.region_name} · {latestRun.disaster_type || 'flood'}</span>}
      </div>
      {(mapAvailable || previewAvailable) ? (
        <>
          {previewAvailable ? (
            <div className="grid gap-3 md:grid-cols-2">
              <figure className="rounded-lg border overflow-hidden bg-slate-50">
                <img src={imagery.before} alt="Pre-disaster satellite preview of the study area" className="h-64 w-full object-contain" />
                <figcaption className="border-t px-3 py-2 text-xs text-slate-700"><b>Before (pre-disaster)</b>{acq.before ? ` · acquired ${acq.before}` : ''} · {latestRun?.sensor_used || 'satellite'}</figcaption>
              </figure>
              <figure className="rounded-lg border overflow-hidden bg-slate-50">
                <img src={imagery.after} alt="Post-disaster satellite preview of the study area" className="h-64 w-full object-contain" />
                <figcaption className="border-t px-3 py-2 text-xs text-slate-700"><b>After (post-disaster)</b>{acq.after ? ` · acquired ${acq.after}` : ''} · {latestRun?.sensor_used || 'satellite'}</figcaption>
              </figure>
            </div>
          ) : (
            <p className="text-sm text-slate-500">Before/after preview images were not generated for this run. Re-run the analysis to generate them.</p>
          )}
          {mapAvailable && (
            <figure className="rounded-lg border overflow-hidden">
              <img src={imagery.changeMap} alt="Satellite-derived change screening map; requires field verification" className="max-h-[520px] w-full object-contain" />
              <figcaption className="border-t bg-slate-50 px-3 py-2 text-xs text-slate-600">
                Change screening map from the latest completed satellite run{latestRun?.region_name ? ` · ${latestRun.region_name}` : ''}{latestRun?.disaster_type ? ` · ${latestRun.disaster_type}` : ''}{latestRun?.sensor_used ? ` · ${latestRun.sensor_used}` : ''}.
              </figcaption>
            </figure>
          )}
          {imageryLoading && <p className="text-xs text-slate-500">Loading satellite imagery…</p>}
          {imageryError && <p className="text-xs text-red-600">{imageryError}</p>}
        </>
      ) : <p className="text-sm text-slate-500">No live analysis map yet. Run an analysis above to generate the before/after comparison and change map.</p>}
    </div>

    <div className="panel space-y-4 p-5">
      <div className="flex items-center gap-2"><Satellite className="h-5 w-5 text-[#0D9488]" /><h2 className="font-bold text-[#10243A]">Run satellite change analysis</h2></div>
      <p className="text-sm text-slate-600">Choose any area, any before/after dates (or a recent rolling window) and any supported disaster type. Auto tries Sentinel-2 and falls back to cloud-independent Sentinel-1 SAR for flood when optical imagery is too cloudy.</p>

      <div className="grid gap-3 md:grid-cols-3">
        <label className="text-sm font-medium text-slate-700">Disaster type
          <select value={disasterType} onChange={(e) => setDisasterType(e.target.value)} className={`mt-1 ${inputClass}`}>
            {DISASTERS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
          </select>
        </label>
        <label className="text-sm font-medium text-slate-700">Mode
          <select value={mode} onChange={(e) => setMode(e.target.value)} className={`mt-1 ${inputClass}`}>
            <option value="auto">Auto (recommended)</option>
            <option value="sentinel1">Sentinel-1 SAR (flood only)</option>
            <option value="sentinel2">Sentinel-2 optical</option>
          </select>
        </label>
        <label className="text-sm font-medium text-slate-700">Region label (optional)
          <input type="text" value={regionName} onChange={(e) => setRegionName(e.target.value)} placeholder="e.g. Los Angeles County" className={`mt-1 ${inputClass}`} />
        </label>
      </div>

      <div className="space-y-3 rounded-lg border p-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm font-semibold text-slate-700">Study area</span>
          <select value={areaMode} onChange={(e) => setAreaMode(e.target.value)} className="rounded-md border px-3 py-1.5 text-sm">
            <option value="bbox">Bounding box</option>
            <option value="point">Point + radius</option>
          </select>
        </div>
        {areaMode === 'bbox' ? (
          <div className="grid gap-2 sm:grid-cols-4">
            <label className="text-xs text-slate-600">West (lon)<input type="number" step="any" value={bbox.west} onChange={(e) => setBbox({ ...bbox, west: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">South (lat)<input type="number" step="any" value={bbox.south} onChange={(e) => setBbox({ ...bbox, south: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">East (lon)<input type="number" step="any" value={bbox.east} onChange={(e) => setBbox({ ...bbox, east: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">North (lat)<input type="number" step="any" value={bbox.north} onChange={(e) => setBbox({ ...bbox, north: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
          </div>
        ) : (
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="text-xs text-slate-600">Latitude<input type="number" step="any" value={point.lat} onChange={(e) => setPoint({ ...point, lat: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">Longitude<input type="number" step="any" value={point.lon} onChange={(e) => setPoint({ ...point, lon: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">Radius (km)<input type="number" step="any" value={point.radiusKm} onChange={(e) => setPoint({ ...point, radiusKm: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
          </div>
        )}
      </div>

      <div className="space-y-3 rounded-lg border p-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-sm font-semibold text-slate-700">Date window</span>
          <select value={dateMode} onChange={(e) => setDateMode(e.target.value)} className="rounded-md border px-3 py-1.5 text-sm">
            <option value="dates">Fixed before/after dates</option>
            <option value="rolling">Recent (rolling, ends today)</option>
          </select>
        </div>
        {dateMode === 'dates' ? (
          <div className="grid gap-2 sm:grid-cols-4">
            <label className="text-xs text-slate-600">Before from<input type="date" value={dates.beforeFrom} onChange={(e) => setDates({ ...dates, beforeFrom: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">Before to<input type="date" value={dates.beforeTo} onChange={(e) => setDates({ ...dates, beforeTo: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">After from<input type="date" value={dates.afterFrom} onChange={(e) => setDates({ ...dates, afterFrom: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">After to<input type="date" value={dates.afterTo} onChange={(e) => setDates({ ...dates, afterTo: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
          </div>
        ) : (
          <div className="grid gap-2 sm:grid-cols-3">
            <label className="text-xs text-slate-600">Recent days (post-event)<input type="number" min="1" max="365" value={rolling.recentDays} onChange={(e) => setRolling({ ...rolling, recentDays: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">Baseline days (pre-event)<input type="number" min="1" max="366" value={rolling.baselineDays} onChange={(e) => setRolling({ ...rolling, baselineDays: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
            <label className="text-xs text-slate-600">Gap days between windows<input type="number" min="0" max="90" value={rolling.gapDays} onChange={(e) => setRolling({ ...rolling, gapDays: e.target.value })} className={`mt-1 ${inputClass}`} /></label>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={run} disabled={busy || !status?.configured || hasActive}><Play className="h-4 w-4" />{busy ? 'Starting…' : 'Run analysis'}</Button>
        {!status?.configured && <p className="text-xs text-amber-800">Add CDSE_CLIENT_ID and CDSE_CLIENT_SECRET to satellite/.env (copy from .env.example) before starting an analysis.</p>}
      </div>
    </div>

    <div className="panel p-5">
      <h2 className="mb-3 font-bold text-[#10243A]">Analysis history</h2>
      {loading ? <Spinner label="Loading satellite jobs…" /> : jobs.length === 0 ? <p className="text-sm text-slate-500">No analyses have been run from this AEGIS installation.</p> : <div className="space-y-3">
        {jobs.map((j) => {
          const jobSeverity = j.result_json?.severity || (j.job_id === latestRun?.job_id ? severity : null);
          return (
            <div key={j.job_id} className="rounded-lg border p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold">{j.job_id} · {j.disaster_type || 'flood'} · {j.mode}</p>
                  <p className="text-xs text-slate-500">{j.region_name || 'Custom AOI'} · {j.created_at ? new Date(j.created_at).toLocaleString() : ''}</p>
                  <p className="text-xs text-slate-500">{aoiSummary(j)}{dateSummary(j) ? ` · ${dateSummary(j)}` : ''}</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {jobSeverity && (
                    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-semibold ${SEVERITY_STYLE[jobSeverity.level] || SEVERITY_STYLE.unknown}`}>
                      <Activity className="h-3 w-3" aria-hidden="true" />Severity: {jobSeverity.label || jobSeverity.level}{typeof jobSeverity.score === 'number' ? ` (${jobSeverity.score})` : ''}
                    </span>
                  )}
                  <span className="inline-flex items-center gap-1 text-xs font-semibold">
                    {j.status === 'completed' ? <CheckCircle2 className="h-4 w-4 text-green-600" /> : j.status === 'failed' ? <XCircle className="h-4 w-4 text-red-600" /> : <Clock3 className="h-4 w-4 text-amber-600" />}
                    {j.status}
                  </span>
                </div>
              </div>
              {j.error_message && <p className="mt-2 text-xs text-red-700">{j.error_message}</p>}
              {j.result_json && (
                <p className="mt-2 text-xs text-slate-600">
                  Sensor used: {j.result_json.sensor_used || j.result_json.sensor || 'See run metadata'}
                  {jobSeverity?.affected_percent !== undefined && jobSeverity?.affected_percent !== null ? ` · ${Number(jobSeverity.affected_percent).toFixed(2)}% affected` : ''}
                  {jobSeverity?.basis ? ` · ${jobSeverity.basis}` : ''}
                </p>
              )}
            </div>
          );
        })}
      </div>}
    </div>
  </div>;
}
