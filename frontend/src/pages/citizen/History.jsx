import { useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Alert } from '@/components/common/Alert';
import { PageTitle, Spinner, EmptyState } from '@/components/common/Feedback';
import { ReportList } from '@/components/dashboard/ReportList';
import { useAuth } from '@/context/AuthContext';
import { useMyIncidents } from '@/hooks/useIncidents';
import { STATUSES } from '@/utils/constants';
import { cn } from '@/utils/cn';

export default function History() {
  const { user } = useAuth();
  const { mine, loading, error, reload } = useMyIncidents(user);
  const [filter, setFilter] = useState('all');
  const shown = filter === 'all' ? mine : mine.filter((i) => i.status === filter);
  const tabs = [{ value: 'all', label: 'All' }, ...STATUSES];

  return (
    <>
      <PageTitle title="My reports">
        <Button variant="outline" onClick={reload} loading={loading}>{!loading && <RefreshCw className="h-4 w-4" aria-hidden="true" />}Refresh</Button>
      </PageTitle>
      <div role="group" aria-label="Filter by status" className="mb-4 flex flex-wrap gap-2">
        {tabs.map((t) => (
          <button key={t.value} type="button" aria-pressed={filter === t.value} onClick={() => setFilter(t.value)}
            className={cn('h-10 rounded-full border px-4 text-sm font-semibold', filter === t.value ? 'border-navy-800 bg-navy-800 text-white' : 'border-navy-200 bg-white text-navy-800 hover:bg-navy-50')}>
            {t.label}{t.value !== 'all' && <span className="ml-1.5 text-xs opacity-80">{mine.filter((i) => i.status === t.value).length}</span>}
          </button>
        ))}
      </div>
      <div className="panel">
        {loading ? <div className="px-4"><Spinner label="Loading your reports…" /></div>
          : error ? <div className="p-4"><Alert variant="error" title="Could not load your reports">{error}</Alert></div>
          : shown.length === 0 ? <EmptyState title={filter === 'all' ? 'No reports yet' : 'No reports with this status'} action={filter === 'all' && <Link to="/report"><Button>Report an incident</Button></Link>}>{filter === 'all' ? 'Reports submitted from this device appear here.' : 'Try another status filter.'}</EmptyState>
          : <ReportList incidents={shown} />}
      </div>
      <p className="mt-3 text-xs text-slate-600">History shows reports submitted from this device or linked to your account. Status updates come from the emergency department.</p>
    </>
  );
}
