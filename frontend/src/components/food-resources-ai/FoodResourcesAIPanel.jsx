import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Boxes,
  Clock,
  RefreshCw,
  ShieldCheck,
  ShipWheel,
  Truck,
  Users,
} from 'lucide-react';
import { fetchFoodResourcesSummary } from './api.js';
import {
  deliveryFlagLabels,
  formatAgeHours,
  formatQuantity,
  formatTimestamp,
  isStaleAnalysis,
  statusClass,
  urgencyClass,
  verificationLabel,
} from './format.js';
import { FoodResourcesChat } from './FoodResourcesChat.jsx';

/**
 * Food & Resources AI decision-support panel.
 *
 * Fetches the live analysis from GET /api/v1/resources/ai/summary using the
 * signed-in AEGIS user's token. AI content is labelled as suggestions only —
 * officers approve or reject every allocation in the existing AEGIS workflow.
 * No sample or mock data is ever rendered as live information.
 */
export function FoodResourcesAIPanel({
  getToken,
  token,
  baseUrl,
  fetchImpl,
  autoLoad = true,
  staleAfterMinutes = 30,
  chat = true,
}) {
  const [analysis, setAnalysis] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = await fetchFoodResourcesSummary({ getToken, token, baseUrl, fetchImpl });
      if (!payload || typeof payload.analysis !== 'object' || payload.analysis === null) {
        throw new Error('The server response did not include an analysis object.');
      }
      setAnalysis(payload.analysis);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [getToken, token, baseUrl, fetchImpl]);

  useEffect(() => {
    if (autoLoad) loadSummary();
  }, [autoLoad, loadSummary]);

  const header = (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2">
        <ShieldCheck className="h-5 w-5 text-[#16A34A]" aria-hidden="true" />
        <h2 className="text-base font-bold text-[#10243A]">Food &amp; Resources AI Situation Report</h2>
      </div>
      <button
        type="button"
        onClick={loadSummary}
        disabled={loading}
        aria-label="Refresh Food and Resources AI analysis"
        className="inline-flex items-center gap-1 rounded-md border border-[#E2E8F0] px-3 py-1 text-xs font-semibold text-[#10243A] hover:bg-[#F4F7FA] disabled:opacity-50"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        {loading ? 'Refreshing…' : 'Refresh AI'}
      </button>
    </div>
  );

  if (!analysis && loading) {
    return (
      <section aria-busy="true" className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-4">
        {header}
        <p role="status" className="text-sm text-[#64748B]">
          Loading Food &amp; Resources AI analysis from AEGIS…
        </p>
      </section>
    );
  }

  if (!analysis && error) {
    return (
      <section role="alert" className="space-y-3 rounded-xl border border-red-200 bg-red-50 p-4">
        {header}
        <p className="text-sm font-semibold text-red-800">Could not load Food &amp; Resources AI analysis.</p>
        <p className="text-xs text-red-700">
          {error.message || 'Request failed.'}
          {error.code ? ` (${error.code})` : ''}
        </p>
        <p className="text-xs text-red-700">No figures are shown because no live AEGIS data was retrieved.</p>
      </section>
    );
  }

  if (!analysis) {
    return (
      <section className="space-y-3 rounded-xl border border-[#E2E8F0] bg-white p-4">
        {header}
        <p className="text-sm text-[#64748B]">No analysis loaded yet. Use Refresh AI to fetch live AEGIS data.</p>
      </section>
    );
  }

  const isNoData = analysis.data_status === 'no_data';
  const stale = isStaleAnalysis(analysis, staleAfterMinutes);
  const shortages = (analysis.shortages_and_surplus || []).filter((s) => s.status === 'SHORTAGE');
  const delayed = analysis.delayed_or_incomplete_deliveries || [];
  const expiry = analysis.expiry_warnings || [];
  const staleStock = analysis.stale_inventory_warnings || [];
  const unacked = analysis.unacknowledged_assignments || [];
  const allocations = analysis.suggested_allocations || [];
  const inventory = analysis.available_inventory || [];
  const highDemand = analysis.high_demand_location_flags || [];
  const gaps = analysis.data_gaps || [];
  const rescue = analysis.water_rescue_indicators || [];
  const issues = analysis.input_issues || [];

  return (
    <section className="space-y-4" aria-label="Food and Resources AI decision support">
      <div className="rounded-xl border border-[#16A34A]/30 bg-white p-4 shadow-panel">
        {header}
        <p className="mt-2 text-[11px] text-[#64748B]">
          Generated {formatTimestamp(analysis.generated_at)} · source: {analysis.data_source || 'unknown'} · status:{' '}
          {analysis.data_status} · narrative: {analysis.sitrep_source}
        </p>

        {analysis.is_mock_ai && (
          <p role="alert" className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs font-semibold text-amber-900">
            Warning: this analysis is marked as mock/sample data ({analysis.mock_data_warning || 'not live'}). Do not treat it as live AEGIS information.
          </p>
        )}
        {stale && (
          <p role="status" className="mt-2 rounded-md border border-amber-300 bg-amber-50 p-2 text-xs text-amber-900">
            Stale analysis: generated at {formatTimestamp(analysis.generated_at)}. Refresh before making decisions.
          </p>
        )}
        {error && (
          <p role="alert" className="mt-2 rounded-md border border-red-300 bg-red-50 p-2 text-xs text-red-800">
            Refresh failed ({error.message || 'request error'}); showing the last successfully loaded analysis.
          </p>
        )}
        {analysis.sensitivity_redacted && (
          <p role="status" className="mt-2 rounded-md border border-slate-300 bg-slate-50 p-2 text-xs text-slate-700">
            Warehouse, organisation and coordinate details are withheld for your access level.
          </p>
        )}

        <p className="mt-2 text-sm text-[#334155]">{analysis.situation_report}</p>
        <p className="mt-2 text-[11px] text-[#64748B]">{analysis.disclaimer}</p>
      </div>

      {isNoData && (
        <div role="status" className="rounded-xl border border-[#E2E8F0] bg-slate-50 p-4 text-sm text-slate-700">
          <p className="font-semibold">No usable AEGIS data was returned.</p>
          <p className="mt-1 text-xs">
            Demand, stock and delivery figures are unknown (not zero).{' '}
            {gaps.length ? gaps.map((g) => g.message).join(' ') : 'Check the AEGIS data source configuration.'}
          </p>
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-xl border border-red-200 bg-red-50 p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-red-800">
            <AlertTriangle className="h-4 w-4" aria-hidden="true" /> Shortages
          </p>
          <p className="mt-1 text-2xl font-extrabold text-red-900">{shortages.length}</p>
        </div>
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-amber-800">
            <Users className="h-4 w-4" aria-hidden="true" /> High-demand locations
          </p>
          <p className="mt-1 text-2xl font-extrabold text-amber-900">{highDemand.length}</p>
        </div>
        <div className="rounded-xl border border-orange-200 bg-orange-50 p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-orange-800">
            <Truck className="h-4 w-4" aria-hidden="true" /> Delayed / incomplete
          </p>
          <p className="mt-1 text-2xl font-extrabold text-orange-900">{delayed.length}</p>
        </div>
        <div className="rounded-xl border border-yellow-200 bg-yellow-50 p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-yellow-900">
            <Clock className="h-4 w-4" aria-hidden="true" /> Unacknowledged assignments
          </p>
          <p className="mt-1 text-2xl font-extrabold text-yellow-900">{unacked.length}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <Boxes className="h-4 w-4" aria-hidden="true" /> Stale stock records
          </p>
          <p className="mt-1 text-2xl font-extrabold text-slate-900">{staleStock.length}</p>
        </div>
      </div>

      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 overflow-x-auto">
        <h3 className="mb-2 text-sm font-bold text-[#10243A]">Resource Demand vs Reported Supply</h3>
        <p className="mb-2 text-[11px] text-[#64748B]">
          Stock is reported by organisations and is not confirmed physically available unless marked verified. Expired and zero stock is excluded.
        </p>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[#E2E8F0] text-[#64748B]">
            <tr>
              <th scope="col" className="py-2 pr-3">Category</th>
              <th scope="col" className="py-2 pr-3">Requested</th>
              <th scope="col" className="py-2 pr-3">Reported / estimated</th>
              <th scope="col" className="py-2 pr-3">Unquantified</th>
              <th scope="col" className="py-2 pr-3">Usable reported</th>
              <th scope="col" className="py-2 pr-3">Verified</th>
              <th scope="col" className="py-2 pr-3">Fresh</th>
              <th scope="col" className="py-2 pr-3">Net gap</th>
              <th scope="col" className="py-2">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {(analysis.resource_demand_summary || []).map((row) => (
              <tr key={row.category}>
                <td className="py-2 pr-3 font-semibold capitalize text-[#10243A]">
                  {row.category === 'water' ? 'drinking water' : row.category}
                </td>
                <td className="py-2 pr-3">{formatQuantity(row.requested)}</td>
                <td className="py-2 pr-3">
                  {formatQuantity(row.reported_requested)} / {formatQuantity(row.estimated_requested)}
                </td>
                <td className="py-2 pr-3">{formatQuantity(row.unquantified_requirement_count)}</td>
                <td className="py-2 pr-3">
                  {row.inventory_data_available ? formatQuantity(row.available_usable) : 'stock unknown'}
                </td>
                <td className="py-2 pr-3">{formatQuantity(row.available_verified)}</td>
                <td className="py-2 pr-3">{formatQuantity(row.available_fresh)}</td>
                <td className="py-2 pr-3">{formatQuantity(row.net_gap)}</td>
                <td className="py-2">
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${statusClass(row.status)}`}>
                    {row.status}
                  </span>
                </td>
              </tr>
            ))}
            {(analysis.resource_demand_summary || []).length === 0 && (
              <tr>
                <td colSpan={9} className="py-3 text-center text-[#64748B]">
                  No demand or inventory categories to compare.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {highDemand.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
          <h3 className="mb-2 text-sm font-bold text-amber-900">Unusually High Demand Locations</h3>
          <ul className="list-disc space-y-1 pl-5 text-xs text-amber-900">
            {highDemand.map((flag) => (
              <li key={flag.location}>
                <strong>{flag.location}</strong> — total requested {formatQuantity(flag.total_requested)} (urgency{' '}
                {flag.max_urgency}): {(flag.reasons || []).join('; ')}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 overflow-x-auto">
        <h3 className="mb-1 text-sm font-bold text-[#10243A]">Suggested Distribution Priorities</h3>
        <p className="mb-2 text-[11px] font-semibold text-amber-800">
          Suggestions only — every allocation requires authorised Food &amp; Resources officer approval. AI never approves, allocates or dispatches.
        </p>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[#E2E8F0] text-[#64748B]">
            <tr>
              <th scope="col" className="py-2 pr-3">Destination</th>
              <th scope="col" className="py-2 pr-3">Category</th>
              <th scope="col" className="py-2 pr-3">Requested</th>
              <th scope="col" className="py-2 pr-3">Suggested</th>
              <th scope="col" className="py-2 pr-3">Source</th>
              <th scope="col" className="py-2 pr-3">Availability</th>
              <th scope="col" className="py-2 pr-3">Distance</th>
              <th scope="col" className="py-2 pr-3">Priority</th>
              <th scope="col" className="py-2">Status / approval</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {allocations.map((a, idx) => (
              <tr key={`${a.destination}-${a.category}-${a.source_item_id || idx}`}>
                <td className="py-2 pr-3 font-semibold text-[#10243A]">{a.destination}</td>
                <td className="py-2 pr-3 capitalize">{a.category}</td>
                <td className="py-2 pr-3">{formatQuantity(a.requested_quantity)}</td>
                <td className="py-2 pr-3">{formatQuantity(a.suggested_quantity)}</td>
                <td className="py-2 pr-3">
                  {a.source_warehouse || a.source_organisation || 'no usable stock reported'}
                </td>
                <td className="py-2 pr-3">{a.source_availability_status || 'n/a'}</td>
                <td className="py-2 pr-3">{a.distance_km === null || a.distance_km === undefined ? 'unknown' : `${a.distance_km} km`}</td>
                <td className="py-2 pr-3">
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${urgencyClass(a.priority)}`}>
                    {a.priority}
                  </span>
                </td>
                <td className="py-2">
                  <span className="rounded-full bg-blue-100 px-2 py-0.5 text-[11px] font-semibold text-blue-800">
                    {a.requires_officer_approval ? 'requires officer approval' : 'review required'} · {a.allocation_status}
                  </span>
                </td>
              </tr>
            ))}
            {allocations.length === 0 && (
              <tr>
                <td colSpan={9} className="py-3 text-center text-[#64748B]">
                  No allocation suggestions are available from the supplied data.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 overflow-x-auto">
          <h3 className="mb-2 text-sm font-bold text-[#10243A]">Delayed, Blocked &amp; Incomplete Deliveries</h3>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#E2E8F0] text-[#64748B]">
              <tr>
                <th scope="col" className="py-2 pr-3">Delivery</th>
                <th scope="col" className="py-2 pr-3">Reported status</th>
                <th scope="col" className="py-2 pr-3">Flags</th>
                <th scope="col" className="py-2 pr-3">Destination</th>
                <th scope="col" className="py-2">Assigned to</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {delayed.map((d) => (
                <tr key={d.delivery_id}>
                  <td className="py-2 pr-3 font-semibold">{d.delivery_id}</td>
                  <td className="py-2 pr-3">{d.reported_status || d.status || 'unknown'}</td>
                  <td className="py-2 pr-3">{deliveryFlagLabels(d).join(', ') || 'flagged'}</td>
                  <td className="py-2 pr-3">{d.destination || 'not recorded'}</td>
                  <td className="py-2">{d.assigned_to || 'not recorded'}</td>
                </tr>
              ))}
              {delayed.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-3 text-center text-[#64748B]">
                    {(analysis.delivery_status_summary || {}).total_deliveries
                      ? 'No delayed, blocked, incomplete or overdue deliveries flagged.'
                      : 'No delivery records supplied — delivery progress is unknown (not zero).'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 overflow-x-auto">
          <h3 className="mb-2 text-sm font-bold text-[#10243A]">Unacknowledged Assignments</h3>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#E2E8F0] text-[#64748B]">
              <tr>
                <th scope="col" className="py-2 pr-3">Record</th>
                <th scope="col" className="py-2 pr-3">Assigned to</th>
                <th scope="col" className="py-2 pr-3">Age</th>
                <th scope="col" className="py-2">Acknowledgement</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {unacked.map((u) => (
                <tr key={`${u.record_type}-${u.record_id}`}>
                  <td className="py-2 pr-3 font-semibold">
                    {u.record_type} {u.record_id}
                  </td>
                  <td className="py-2 pr-3">{u.assigned_to || 'not recorded'}</td>
                  <td className="py-2 pr-3">{formatAgeHours(u.age_hours)}</td>
                  <td className="py-2">{u.acknowledgement_overdue ? 'overdue — follow up' : 'awaiting acknowledgement'}</td>
                </tr>
              ))}
              {unacked.length === 0 && (
                <tr>
                  <td colSpan={4} className="py-3 text-center text-[#64748B]">
                    No unacknowledged assignments found in the supplied records.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="rounded-xl border border-[#E2E8F0] bg-white p-4 overflow-x-auto">
        <h3 className="mb-2 text-sm font-bold text-[#10243A]">Reported Inventory</h3>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[#E2E8F0] text-[#64748B]">
            <tr>
              <th scope="col" className="py-2 pr-3">Item</th>
              <th scope="col" className="py-2 pr-3">Category</th>
              <th scope="col" className="py-2 pr-3">Quantity</th>
              <th scope="col" className="py-2 pr-3">Verification</th>
              <th scope="col" className="py-2 pr-3">Freshness</th>
              <th scope="col" className="py-2 pr-3">Expiry</th>
              <th scope="col" className="py-2">Warehouse / organisation</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {inventory.map((item) => (
              <tr key={item.item_id}>
                <td className="py-2 pr-3 font-semibold">{item.item_id}</td>
                <td className="py-2 pr-3 capitalize">{item.category === 'water' ? 'drinking water' : item.category}</td>
                <td className="py-2 pr-3">
                  {formatQuantity(item.quantity_available)} {item.unit}
                </td>
                <td className="py-2 pr-3">{verificationLabel(item)}</td>
                <td className="py-2 pr-3">
                  {item.stale ? `stale (${item.stale_reason || 'needs re-confirmation'})` : 'fresh'} · updated{' '}
                  {formatTimestamp(item.last_updated)}
                </td>
                <td className="py-2 pr-3">
                  {item.expiry_status === 'not_applicable' ? 'n/a' : `${item.expiry_status} (${formatTimestamp(item.expiry_date)})`}
                </td>
                <td className="py-2">
                  {item.warehouse_name || item.organisation || (analysis.sensitivity_redacted ? 'withheld' : 'not recorded')}
                </td>
              </tr>
            ))}
            {inventory.length === 0 && (
              <tr>
                <td colSpan={7} className="py-3 text-center text-[#64748B]">
                  No usable inventory records supplied — stock is unknown (not confirmed zero).
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="mt-2 text-[11px] text-[#64748B]">
          Expiry warnings: {expiry.length}; stale records: {staleStock.length}. Reported stock is not assumed physically available unless marked verified.
        </p>
      </div>

      {rescue.length > 0 && (
        <div className="rounded-xl border border-sky-200 bg-sky-50 p-4">
          <h3 className="mb-2 flex items-center gap-1.5 text-sm font-bold text-sky-900">
            <ShipWheel className="h-4 w-4" aria-hidden="true" /> Water-Rescue Indicators (not drinking water demand)
          </h3>
          <ul className="list-disc space-y-1 pl-5 text-xs text-sky-900">
            {rescue.map((r, idx) => (
              <li key={`${r.source_ref}-${idx}`}>
                {r.incident_id || r.source_ref} at {r.location}: “{r.phrase}” — referred to Rescue for officer decision.
              </li>
            ))}
          </ul>
        </div>
      )}

      {(gaps.length > 0 || issues.length > 0) && (
        <div className="rounded-xl border border-[#E2E8F0] bg-white p-4">
          <h3 className="mb-2 text-sm font-bold text-[#10243A]">Data Gaps &amp; Input Issues</h3>
          <ul className="list-disc space-y-1 pl-5 text-xs text-[#334155]">
            {gaps.map((g, idx) => (
              <li key={`${g.code}-${idx}`}>
                <strong>{g.code}</strong>: {g.message}
              </li>
            ))}
            {issues.slice(0, 10).map((i, idx) => (
              <li key={`issue-${idx}`}>
                {i.dataset}
                {i.index !== undefined ? `[${i.index}]` : ''}
                {i.field ? `.${i.field}` : ''}: {i.issue}
              </li>
            ))}
          </ul>
          {issues.length > 10 && <p className="mt-1 text-[11px] text-[#64748B]">+{issues.length - 10} more input issue(s).</p>}
        </div>
      )}

      {chat && (
        <FoodResourcesChat getToken={getToken} token={token} baseUrl={baseUrl} fetchImpl={fetchImpl} />
      )}
    </section>
  );
}

export default FoodResourcesAIPanel;
