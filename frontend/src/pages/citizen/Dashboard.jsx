import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Siren, FilePlus2, Map, MessageCircle, Users, ArrowUpRight,
  ShieldCheck, Bell, Building2, Calendar, MapPin
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { EmptyState, Spinner } from '@/components/common/Feedback';
import { Alert } from '@/components/common/Alert';
import { ReportList } from '@/components/dashboard/ReportList';
import { SheltersPanel, AnnouncementsPanel, ContactsPanel } from '@/components/dashboard/AssistancePanels';
import { useAuth } from '@/context/AuthContext';
import { useLanguage } from '@/context/LanguageContext';
import { useMyIncidents } from '@/hooks/useIncidents';
import { SosDialog } from '@/components/reporting/SosDialog';

export default function Dashboard() {
  const { user } = useAuth();
  const { t } = useLanguage();
  const { mine, loading, error, reload } = useMyIncidents(user);
  const [sos, setSos] = useState(false);

  const today = new Date().toLocaleDateString('en-IN', {
    weekday: 'long',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  const actions = [
    { to: '/report', title: t('qaReport'), desc: t('qaReportDesc'), icon: FilePlus2, tone: 'bg-orange-50 text-orange-700' },
    { to: '/citizen/map', title: t('qaMap'), desc: t('qaMapDesc'), icon: Map, tone: 'bg-blue-50 text-blue-700' },
    { to: '/citizen/family', title: t('qaFamily'), desc: t('qaFamilyDesc'), icon: Users, tone: 'bg-emerald-50 text-emerald-700' },
    { to: '/citizen/assistant', title: t('qaAssistant'), desc: t('qaAssistantDesc'), icon: MessageCircle, tone: 'bg-violet-50 text-violet-700' },
    { to: '/assistance', title: t('qaRelief'), desc: t('qaReliefDesc'), icon: Building2, tone: 'bg-teal-50 text-teal-700' },
  ];

  return (
    <div className="space-y-7">
      {/* A. Welcome Banner */}
      <section className="citizen-welcome relative overflow-hidden p-6 sm:p-8">
        <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl">
            <p className="mb-2 inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 px-3 py-1 text-[11px] font-bold uppercase tracking-[.16em] text-teal-200 backdrop-blur">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              {t('citizenRole')} Portal
            </p>
            <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
              {t('welcomeTitle')}
            </h1>
            <p className="mt-2 text-sm leading-6 text-blue-100 sm:text-base">
              {t('welcomeSubtitle')}
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs font-medium text-blue-100/90">
              {user?.name && (
                <span>Signed in as <strong className="text-white">{user.name}</strong></span>
              )}
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {today}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
                GPS used only on SOS / report
              </span>
            </div>
          </div>

          {/* B. Highest-Priority Prominent Red SOS Button */}
          <div className="flex flex-col items-center rounded-2xl border border-white/15 bg-white/10 p-5 text-center backdrop-blur-sm sm:min-w-[260px]">
            <button
              type="button"
              onClick={() => setSos(true)}
              className="group relative flex h-32 w-32 flex-col items-center justify-center rounded-full bg-[#DC2626] text-white shadow-[0_0_0_8px_rgba(220,38,38,0.28)] transition hover:scale-[1.03] hover:bg-red-700 focus:outline-none focus:ring-4 focus:ring-red-300"
              aria-label={t('sosLabel')}
            >
              <span className="absolute inset-0 animate-ping rounded-full bg-[#DC2626]/40" aria-hidden="true" />
              <Siren className="relative h-9 w-9" aria-hidden="true" />
              <span className="relative mt-1 text-lg font-extrabold tracking-wider">SOS</span>
            </button>
            <p className="mt-4 text-sm font-extrabold tracking-wide text-white">{t('sosLabel')}</p>
            <p className="mt-1 max-w-[210px] text-xs leading-4 text-blue-100">{t('sosSubtext')}</p>
          </div>
        </div>
      </section>

      {/* C. Quick Action Cards */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h2 className="panel-title">{t('quickActionsTitle')}</h2>
            <p className="text-sm text-[#64748B]">Direct access to reporting, maps, guidance, and relief.</p>
          </div>
          <Link to="/citizen/sos" className="text-xs font-semibold text-[#DC2626] hover:underline">
            Open SOS Page →
          </Link>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
          {actions.map((a) => {
            const Icon = a.icon;
            return (
              <Link
                key={a.to}
                to={a.to}
                className="citizen-section-card group flex flex-col p-4 transition hover:-translate-y-0.5 hover:border-[#0D9488]/40 hover:shadow-md"
              >
                <span className={`mb-3 inline-flex w-fit rounded-xl p-2.5 ${a.tone}`}>
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </span>
                <h3 className="flex items-center justify-between text-sm font-bold text-[#10243A]">
                  <span>{a.title}</span>
                  <ArrowUpRight className="h-4 w-4 shrink-0 opacity-40 transition group-hover:opacity-100" aria-hidden="true" />
                </h3>
                <p className="mt-1.5 flex-1 text-xs leading-5 text-[#64748B]">{a.desc}</p>
              </Link>
            );
          })}
        </div>
      </section>

      {/* D. My Requests & E. Announcements / F. Nearby Assistance */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <section className="citizen-section-card overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
            <div>
              <h2 className="panel-title">{t('myRequestsTitle')}</h2>
              <p className="text-xs text-[#64748B]">Only reports linked to your authenticated account are shown.</p>
            </div>
            <Link className="text-sm font-semibold text-[#0D9488] hover:underline" to="/citizen/history">
              {t('viewAll')}
            </Link>
          </div>
          {loading ? (
            <div className="px-4"><Spinner label="Loading your requests…" /></div>
          ) : error ? (
            <div className="p-4">
              <Alert variant="error" title="Could not load requests" action={<Button size="sm" variant="outline" onClick={reload}>{t('retry')}</Button>}>
                {error}
              </Alert>
            </div>
          ) : mine.length ? (
            <ReportList incidents={mine.slice(0, 5)} />
          ) : (
            <EmptyState title={t('noRequests')} action={<Link to="/report"><Button>{t('submitFirst')}</Button></Link>}>
              Once you submit a report and the server confirms it, its status and updates will appear here.
            </EmptyState>
          )}
        </section>

        <div className="space-y-6">
          <AnnouncementsPanel />
          <SheltersPanel compact />
          <ContactsPanel />
        </div>
      </div>

      {/* Important Safety Notice */}
      <div className="rounded-xl border border-blue-200 bg-blue-50/80 p-4 text-sm text-[#10243A]">
        <div className="flex items-center gap-2 font-semibold text-[#2563EB]">
          <Bell className="h-4 w-4" aria-hidden="true" />
          Important Safety Notice
        </div>
        <p className="mt-1 text-[#172B4D]">{t('safetyTip')}</p>
      </div>

      <SosDialog open={sos} onClose={() => setSos(false)} />
    </div>
  );
}
