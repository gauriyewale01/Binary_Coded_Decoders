import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard, FilePlus2, History, LifeBuoy, UserCircle, LogOut, Siren, LogIn,
  Map, Bot, Users, Menu, X, Bell, Search, Globe, PanelLeftClose, PanelLeftOpen, MapPin
} from 'lucide-react';
import { Logo } from '@/components/common/Logo';
import GlobalAegisAssistant from '@/components/common/GlobalAegisAssistant';
import { Button } from '@/components/ui/button';
import { SosDialog } from '@/components/reporting/SosDialog';
import { useAuth } from '@/context/AuthContext';
import { useLanguage } from '@/context/LanguageContext';
import { SUPPORTED_LANGUAGES } from '@/i18n/translations';
import { cn } from '@/utils/cn';

const sideLinkCls = ({ isActive }) =>
  cn(
    'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors',
    isActive
      ? 'bg-[#0D9488] text-white shadow-sm'
      : 'text-slate-200 hover:bg-[#193B5A] hover:text-white'
  );

export function CitizenLayout() {
  const { user, signOut } = useAuth();
  const { lang, setLang, t } = useLanguage();
  const navigate = useNavigate();
  const location = useLocation();
  const [sos, setSos] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [locStatus, setLocStatus] = useState('checking'); // checking | granted | denied | off

  useEffect(() => {
    if (!navigator.permissions?.query) {
      setLocStatus('off');
      return;
    }
    let mounted = true;
    navigator.permissions
      .query({ name: 'geolocation' })
      .then((res) => {
        if (!mounted) return;
        setLocStatus(res.state === 'granted' ? 'granted' : res.state === 'denied' ? 'denied' : 'off');
        res.onchange = () => {
          if (mounted) {
            setLocStatus(res.state === 'granted' ? 'granted' : res.state === 'denied' ? 'denied' : 'off');
          }
        };
      })
      .catch(() => {
        if (mounted) setLocStatus('off');
      });
    return () => {
      mounted = false;
    };
  }, []);

  const items = user
    ? [
        { to: '/citizen', label: t('navDashboard'), icon: LayoutDashboard, end: true },
        { to: '/citizen/sos', label: t('navSos'), icon: Siren },
        { to: '/report', label: t('navReport'), icon: FilePlus2 },
        { to: '/citizen/history', label: t('navRequests'), icon: History },
        { to: '/citizen/map', label: t('navMap'), icon: Map },
        { to: '/citizen/family', label: t('navFamily'), icon: Users },
        { to: '/citizen/assistant', label: t('navAssistant'), icon: Bot },
        { to: '/assistance', label: t('navRelief'), icon: LifeBuoy },
        { to: '/citizen/notifications', label: t('navNotifications'), icon: Bell },
        { to: '/citizen/profile', label: t('navProfile'), icon: UserCircle },
      ]
    : [
        { to: '/citizen/sos', label: t('navSos'), icon: Siren },
        { to: '/report', label: t('navReport'), icon: FilePlus2 },
        { to: '/citizen/map', label: t('navMap'), icon: Map },
        { to: '/citizen/family', label: t('navFamily'), icon: Users },
        { to: '/citizen/safety', label: t('navAssistant'), icon: Bot },
        { to: '/assistance', label: t('navRelief'), icon: LifeBuoy },
        { to: '/citizen/notifications', label: t('navNotifications'), icon: Bell },
      ];

  const pageTitle = (() => {
    const p = location.pathname;
    if (p === '/citizen') return t('navDashboard');
    if (p.startsWith('/citizen/sos')) return t('navSos');
    if (p.startsWith('/report') || p.startsWith('/citizen/report')) return t('navReport');
    if (p.startsWith('/citizen/history')) return t('navRequests');
    if (p.startsWith('/citizen/map')) return t('navMap');
    if (p.startsWith('/citizen/family')) return t('navFamily');
    if (p.startsWith('/citizen/assistant') || p.startsWith('/citizen/safety')) return t('navAssistant');
    if (p.startsWith('/assistance')) return t('navRelief');
    if (p.startsWith('/citizen/notifications')) return t('navNotifications');
    if (p.startsWith('/citizen/profile')) return t('navProfile');
    return 'AEGIS';
  })();

  const handleSearch = (e) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;
    if (user) {
      navigate(`/citizen/history?q=${encodeURIComponent(q)}`);
    } else {
      navigate('/assistance');
    }
  };

  const out = async () => {
    await signOut();
    navigate('/');
  };

  return (
    <div className="flex min-h-screen bg-[#F4F7FA] text-[#172B4D]">
      {/* Mobile drawer backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Left Deep Navy Sidebar */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 flex flex-col bg-[#10243A] text-white transition-all duration-200 lg:static',
          collapsed ? 'w-20' : 'w-64',
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-white/10 px-4">
          {!collapsed && <Logo dark to={user ? '/citizen' : '/'} subtitle={false} />}
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            className="hidden rounded-lg p-1.5 text-slate-300 hover:bg-[#193B5A] hover:text-white lg:inline-flex"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            {collapsed ? <PanelLeftOpen className="h-5 w-5" /> : <PanelLeftClose className="h-5 w-5" />}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-lg p-1.5 text-slate-300 hover:bg-[#193B5A] lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav aria-label="Citizen Navigation" className="flex-1 space-y-1 overflow-y-auto p-3">
          {items.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={sideLinkCls}
              onClick={() => setMobileOpen(false)}
              title={collapsed ? label : undefined}
            >
              <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
              {!collapsed && <span className="truncate">{label}</span>}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-white/10 p-3">
          <button
            type="button"
            onClick={() => setSos(true)}
            className={cn(
              'flex w-full items-center justify-center gap-2 rounded-lg bg-[#DC2626] px-3 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-red-700',
              collapsed && 'px-0'
            )}
          >
            <Siren className="h-5 w-5 shrink-0" aria-hidden="true" />
            {!collapsed && <span>{t('sosLabel')}</span>}
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Navigation Bar */}
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-[#E2E8F0] bg-white/95 px-4 backdrop-blur lg:px-6">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-2 text-[#172B4D] hover:bg-slate-100 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="hidden min-w-0 lg:block">
            <h1 className="truncate text-base font-bold text-[#10243A]">{pageTitle}</h1>
          </div>

          <form onSubmit={handleSearch} className="relative hidden max-w-sm flex-1 md:block lg:ml-4">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('searchPlaceholder')}
              className="w-full rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] py-2 pl-9 pr-3 text-sm text-[#172B4D] placeholder:text-[#64748B] focus:border-[#0D9488] focus:bg-white focus:outline-none"
            />
          </form>

          <div className="ml-auto flex items-center gap-2 sm:gap-2.5">
            <span
              className={cn(
                'hidden items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium xl:inline-flex',
                locStatus === 'granted'
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-[#E2E8F0] bg-slate-50 text-[#64748B]'
              )}
              title="Browser location permission status"
            >
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              {locStatus === 'granted' ? t('locationDetected') : t('locationOff')}
            </span>

            <Button variant="danger" size="sm" onClick={() => setSos(true)}>
              <Siren className="h-4 w-4" aria-hidden="true" />
              <span className="hidden sm:inline">SOS</span>
            </Button>

            <div className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2 py-1">
              <Globe className="h-3.5 w-3.5 text-[#64748B]" aria-hidden="true" />
              <select
                value={lang}
                onChange={(e) => setLang(e.target.value)}
                aria-label="Select language"
                className="bg-transparent text-xs font-semibold text-[#172B4D] focus:outline-none"
              >
                {SUPPORTED_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>{l.short}</option>
                ))}
              </select>
            </div>

            <Link
              to="/citizen/notifications"
              className="relative rounded-lg border border-[#E2E8F0] p-2 text-[#172B4D] hover:bg-slate-50"
              aria-label={t('navNotifications')}
            >
              <Bell className="h-4 w-4" />
            </Link>

            {user ? (
              <div className="flex items-center gap-2 border-l border-[#E2E8F0] pl-2 sm:pl-3">
                <Link to="/citizen/profile" className="hidden text-right sm:block">
                  <span className="block text-sm font-semibold leading-tight text-[#172B4D]">{user.name}</span>
                  <span className="block text-[11px] font-medium text-[#0D9488]">{t('citizenRole')}</span>
                </Link>
                <Button variant="outline" size="sm" onClick={out}>
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  <span className="hidden sm:inline">{t('logout')}</span>
                </Button>
              </div>
            ) : (
              <Link to="/login">
                <Button variant="outline" size="sm">
                  <LogIn className="h-4 w-4" aria-hidden="true" />
                  {t('signIn')}
                </Button>
              </Link>
            )}
          </div>
        </header>

        <main id="main" className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>

      <SosDialog open={sos} onClose={() => setSos(false)} />
      <GlobalAegisAssistant />
    </div>
  );
}
