import { useEffect, useRef, useState } from 'react';
import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { config } from '@/services/config';
import { hazardMeta, severityMeta, statusMeta } from '@/utils/constants';
import { formatCoord, formatDateTime } from '@/utils/format';
import { cn } from '@/utils/cn';
import { SEVERITIES } from '@/utils/constants';

// Built-in fallback style: OpenStreetMap raster tiles, no API key. Replace via VITE_MAP_STYLE_URL
// (for example an Amazon Location Service style descriptor) for production use.
const FALLBACK_STYLE = {
  version: 8,
  sources: {
    osm: { type: 'raster', tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'], tileSize: 256, maxzoom: 19, attribution: '© OpenStreetMap contributors' },
  },
  layers: [
    { id: 'bg', type: 'background', paint: { 'background-color': '#DDE4EC' } },
    { id: 'osm', type: 'raster', source: 'osm' },
  ],
};

function row(label, value) {
  const p = document.createElement('p');
  p.style.cssText = 'margin:2px 0;font-size:13px;color:#334155';
  const b = document.createElement('strong');
  b.textContent = `${label}: `;
  p.append(b, document.createTextNode(value));
  return p;
}

function popupContent(i) {
  const root = document.createElement('div');
  root.style.maxWidth = '240px';
  const t = document.createElement('p');
  t.style.cssText = 'margin:0 0 6px;font-weight:700;font-size:14px;color:#0A1B33';
  t.textContent = `${hazardMeta(i.hazard_type).label} · ${i.incident_id}`;
  root.append(t, row('Severity', severityMeta(i.severity).label), row('Status', statusMeta(i.status).label), row('Reported', formatDateTime(i.created_at)));
  if (i.approximate) {
    root.append(row('Location', 'Approximate (privacy)'));
  } else {
    root.append(row('Coordinates', `${formatCoord(i.latitude)}, ${formatCoord(i.longitude)}`));
    if (i.description) root.append(row('Details', i.description.length > 120 ? `${i.description.slice(0, 120)}…` : i.description));
  }
  return root;
}

function incidentEl(i, selected) {
  const el = document.createElement('button');
  el.type = 'button';
  el.setAttribute('aria-label', `${hazardMeta(i.hazard_type).label} incident ${i.incident_id}, ${severityMeta(i.severity).label} severity`);
  const size = selected ? 26 : 20;
  el.style.cssText = `width:${size}px;height:${size}px;border-radius:50%;background:${severityMeta(i.severity).color};border:3px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.45);cursor:pointer;padding:0;${i.approximate ? 'opacity:.7;border-style:dashed;' : ''}`;
  return el;
}

export function IncidentMap({
  incidents = [], selectedId = null, onSelect, pickMode = false, picked = null, onPick,
  className, showLegend = true, fitToIncidents = true, ariaLabel = 'Incident map',
}) {
  const container = useRef(null);
  const mapRef = useRef(null);
  const markers = useRef([]);
  const pickMarker = useRef(null);
  const fitted = useRef(false);
  const cb = useRef({ onSelect, onPick, pickMode });
  cb.current = { onSelect, onPick, pickMode };
  const [status, setStatus] = useState('loading'); // loading | ready | nowebgl
  const [tilesFailed, setTilesFailed] = useState(false);

  // Initialise once
  useEffect(() => {
    let map;
    try {
      map = new maplibregl.Map({
        container: container.current,
        style: config.mapStyleUrl || FALLBACK_STYLE,
        center: config.mapCenter,
        zoom: config.mapZoom,
        attributionControl: { compact: true },
      });
    } catch {
      setStatus('nowebgl');
      return undefined;
    }
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), 'top-right');
    map.addControl(new maplibregl.FullscreenControl(), 'top-right');
    const geo = new maplibregl.GeolocateControl({ positionOptions: { enableHighAccuracy: true }, trackUserLocation: false });
    map.addControl(geo, 'top-right');
    map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left');
    geo.on('geolocate', (e) => { if (cb.current.pickMode) cb.current.onPick?.(e.coords.latitude, e.coords.longitude); });
    map.on('load', () => setStatus('ready'));
    map.on('click', (e) => { if (cb.current.pickMode) cb.current.onPick?.(e.lngLat.lat, e.lngLat.lng); });
    map.on('error', (e) => { if (e?.sourceId || e?.tile) setTilesFailed(true); });
    const ro = new ResizeObserver(() => map.resize());
    ro.observe(container.current);
    return () => { ro.disconnect(); map.remove(); mapRef.current = null; markers.current = []; pickMarker.current = null; };
  }, []);

  // Incident markers
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    markers.current.forEach((m) => m.remove());
    markers.current = incidents
      .filter((i) => Number.isFinite(i.latitude) && Number.isFinite(i.longitude))
      .map((i) => {
        const el = incidentEl(i, i.incident_id === selectedId);
        const popup = new maplibregl.Popup({ offset: 16, closeButton: true }).setDOMContent(popupContent(i));
        popup.on('open', () => cb.current.onSelect?.(i));
        return new maplibregl.Marker({ element: el }).setLngLat([i.longitude, i.latitude]).setPopup(popup).addTo(map);
      });
    if (fitToIncidents && !fitted.current && !picked && incidents.length) {
      const valid = incidents.filter((i) => Number.isFinite(i.latitude) && Number.isFinite(i.longitude));
      if (valid.length) {
        fitted.current = true;
        const b = new maplibregl.LngLatBounds();
        valid.forEach((i) => b.extend([i.longitude, i.latitude]));
        map.fitBounds(b, { padding: 60, maxZoom: 13, duration: 0 });
      }
    }
  }, [incidents, selectedId, fitToIncidents, picked, status]);

  // Fly to the selected incident
  useEffect(() => {
    const map = mapRef.current;
    const sel = incidents.find((i) => i.incident_id === selectedId);
    if (map && sel && Number.isFinite(sel.latitude)) map.easeTo({ center: [sel.longitude, sel.latitude], zoom: Math.max(map.getZoom(), 13), duration: 500 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId]);

  // User-selected reporting location
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const valid = picked && Number.isFinite(picked.lat) && Number.isFinite(picked.lng);
    if (!valid) { pickMarker.current?.remove(); pickMarker.current = null; return; }
    if (!pickMarker.current) {
      const m = new maplibregl.Marker({ color: '#D9480F', draggable: true }).setLngLat([picked.lng, picked.lat]).addTo(map);
      m.getElement().setAttribute('aria-label', 'Selected incident location (draggable)');
      m.on('dragend', () => { const p = m.getLngLat(); cb.current.onPick?.(p.lat, p.lng); });
      pickMarker.current = m;
    } else {
      pickMarker.current.setLngLat([picked.lng, picked.lat]);
    }
    map.easeTo({ center: [picked.lng, picked.lat], zoom: Math.max(map.getZoom(), 14), duration: 400 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [picked?.lat, picked?.lng, status]);

  if (status === 'nowebgl') {
    return (
      <div className={cn('flex items-center justify-center rounded-lg border border-surface-line bg-slate-100 p-6 text-center text-sm text-slate-700', className)} role="alert">
        <p>The interactive map needs WebGL, which is not available in this browser. {pickMode ? 'You can still enter latitude and longitude manually.' : 'Incident details are listed on this page.'}</p>
      </div>
    );
  }

  return (
    <div className={cn('relative overflow-hidden rounded-lg border border-surface-line', className)}>
      <div ref={container} className="h-full w-full" role="region" aria-label={ariaLabel} />
      {pickMode && status === 'ready' && (
        <p className="pointer-events-none absolute left-3 top-3 max-w-[70%] rounded-md bg-navy-900/90 px-3 py-1.5 text-xs font-medium text-white">Tap or click the map to set the incident location. Drag the pin to adjust.</p>
      )}
      {tilesFailed && (
        <p role="status" className="absolute left-3 top-3 max-w-[60%] rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900 shadow">Map background could not be loaded (offline or blocked). Markers and coordinates still work.</p>
      )}
      {showLegend && (
        <ul className="absolute bottom-8 right-2 hidden gap-2 rounded-md bg-white/95 px-2.5 py-1.5 text-xs shadow sm:flex" aria-label="Severity legend">
          {SEVERITIES.map((s) => (
            <li key={s.value} className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full" style={{ background: s.color }} />{s.label}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

// Citizen-facing privacy filter: other people's reports are shown with ~1 km precision and no description.
export function toPublicView(incidents, isMine) {
  return incidents.map((i) => (isMine(i) ? i : {
    ...i,
    description: '',
    latitude: Math.round(i.latitude * 100) / 100,
    longitude: Math.round(i.longitude * 100) / 100,
    approximate: true,
  }));
}
