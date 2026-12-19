import { useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutGrid, ClipboardList, ShieldAlert, AlertOctagon, Map, Landmark,
  Users, UserCheck2, Activity, LogOut, DoorOpen, UsersRound,
  LockKeyhole, Route, GitCompareArrows, Radio, BarChart3, Bell,
  UserCircle, Settings, Shield, Package, Menu, X, Search, Globe,
  PanelLeftClose, PanelLeftOpen, ChevronDown, ChevronRight, Sparkles
} from 'lucide-react';
import { Logo } from '@/components/common/Logo';
import GlobalAegisAssistant from '@/components/common/GlobalAegisAssistant';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/context/AuthContext';
import { useIncidents } from '@/hooks/useIncidents';
import { cn } from '@/utils/cn';

function getNavGroups(roleLabel) {
  const isPersonnel = /personnel|staff|officer|member|guard/i.test(roleLabel || '');
  const isRep = /representative|team head|lead|supervisor/i.test(roleLabel || '');

  const main = [
    { to: '/security', label: 'Security Dashboard', icon: LayoutGrid, end: true },
    { to: '/security/ai', label: 'Security AI Briefing', icon: Sparkles },
    { to: '/security/assignments', label: 'Security Assignments', icon: ClipboardList },
    { to: '/security/requests', label: 'Security Requests', icon: ShieldAlert },
    { to: '/security/incidents', label: 'Active Security Incidents', icon: AlertOctagon },
    { to: '/security/map', label: 'Security Operations Map', icon: Map },
  ];

  const operations = isPersonnel
    ? [
        { to: '/security/team-availability', label: 'Team Availability', icon: Activity },
        { to: '/security/evacuation', label: 'Evacuation Management', icon: DoorOpen },
        { to: '/security/crowd', label: 'Crowd Management', icon: UsersRound },
        { to: '/security/restricted-areas', label: 'Restricted Area Management', icon: LockKeyhole },
        { to: '/security/access-coordination', label: 'Access Coordination', icon: Route },
        { to: '/security/field-updates', label: 'Field Updates', icon: Radio },
        { to: '/approvals', label: 'User Approvals', icon: UserCheck2 },
        { to: '/security/notifications', label: 'Notifications', icon: Bell },
      ]
    : [
        ...(!isRep ? [{ to: '/security/organizations', label: 'Organization Management', icon: Landmark }] : []),
        { to: '/security/teams', label: 'Team Management', icon: Users },
        ...(!isRep ? [{ to: '/security/personnel', label: 'Personnel Management', icon: UserCheck2 }] : []),
        { to: '/security/team-availability', label: 'Team Availability', icon: Activity },
        { to: '/security/evacuation', label: 'Evacuation Management', icon: DoorOpen },
        { to: '/security/crowd', label: 'Crowd Management', icon: UsersRound },
        { to: '/security/restricted-areas', label: 'Restricted Area Management', icon: LockKeyhole },
        { to: '/security/access-coordination', label: 'Access Coordination', icon: Route },
        { to: '/security/shared-operations?tab=help', label: 'Help Requests', icon: GitCompareArrows },
        { to: '/security/shared-operations?tab=chat', label: 'Department Chat & Channels', icon: Users },
        { to: '/security/shared-operations?tab=joint', label: 'Joint Operations', icon: ClipboardList },
        { to: '/security/shared-operations?tab=resources', label: 'Shared Resource Monitoring', icon: Package },
        { to: '/security/field-updates', label: 'Field Updates', icon: Radio },
        ...(!isRep ? [{ to: '/security/analytics', label: 'Reports & Analytics', icon: BarChart3 }] : []),
        { to: '/approvals', label: 'User Approvals', icon: UserCheck2 },
        { to: '/security/notifications', label: 'Notifications', icon: Bell },
      ];

  const account = [
    { to: '/security/profile', label: 'My Profile', icon: UserCircle },
    { to: '/security/settings', label: 'Settings', icon: Settings },
  ];

  return [
    { id: 'main', label: 'Main', items: main },
    { id: 'operations', label: 'Operations', items: operations },
    { id: 'account', label: 'Account', items: account },
  ];
}

const sideLinkCls = ({ isActive }) =>
  cn(
    'flex items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium transition-colors',
    isActive
      ? 'bg-[#7C3AED] text-white shadow-sm'
      : 'text-slate-200 hover:bg-[#193B5A] hover:text-white'
  );

export function SecurityLayout() {
  const { user, signOut } = useAuth();
  const { incidents } = useIncidents();
  const navigate = useNavigate();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [lang, setLang] = useState('EN');
  const [searchQuery, setSearchQuery] = useState('');
  const [openGroups, setOpenGroups] = useState({
    main: true,
    operations: true,
    account: true,
  });

  const roleLabel = user?.departmentRole || 'Security Department Head';
  const navGroups = getNavGroups(roleLabel);
  if (user?.role === 'admin' || user?.department === 'Administration') {
    navGroups[0].items = [{ to: '/department', label: 'Administration Control Room', icon: LayoutGrid, end: true }, ...navGroups[0].items];
  }

  const activeCount = (incidents || []).filter((i) => i.status !== 'resolved').length;
  const criticalCount = (incidents || []).filter(
    (i) => i.status !== 'resolved' && i.severity === 'critical'
  ).length;

  const toggleGroup = (id) => {
    setOpenGroups((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const pageTitle = (() => {
    const p = location.pathname;
    for (const g of navGroups) {
      for (const item of g.items) {
        const itemPath = String(item.to).split('?')[0];
        if (item.end ? p === itemPath : p.startsWith(itemPath)) {
          return item.label;
        }
      }
    }
    return 'Security Operations';
  })();

  const handleSearch = (e) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) return;
    navigate(`/security/incidents?q=${encodeURIComponent(q)}`);
  };

  const out = async () => {
    await signOut();
    navigate('/department/login');
  };

  return (
    <div className="flex min-h-screen bg-[#F4F7FA] text-[#172B4D]">
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => setMobileOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Navy Security Sidebar */}
      <aside
        className={cn(
          'fixed inset-y-0 left-0 z-50 flex flex-col bg-[#10243A] text-white transition-all duration-200 lg:static',
          collapsed ? 'w-20' : 'w-64',
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-white/10 px-4">
          {!collapsed && <Logo dark to="/security" subtitle={false} />}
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

        <nav aria-label="Security Department Navigation" className="flex-1 space-y-3 overflow-y-auto p-3">
          {navGroups.map((group) => {
            const isOpen = openGroups[group.id];
            return (
              <div key={group.id}>
                {!collapsed && (
                  <button
                    type="button"
                    onClick={() => toggleGroup(group.id)}
                    className="mb-1 flex w-full items-center justify-between px-2 py-1 text-[10px] font-bold uppercase tracking-wider text-slate-400 hover:text-slate-200"
                  >
                    <span>{group.label}</span>
                    {isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                  </button>
                )}
                {(collapsed || isOpen) && (
                  <div className="space-y-0.5">
                    {group.items.map(({ to, label, icon: Icon, end }) => {
                      const [itemPath, itemQuery] = String(to).split('?');
                      const isActive = itemQuery
                        ? location.pathname === itemPath && location.search === `?${itemQuery}`
                        : (end ? location.pathname === itemPath : location.pathname === itemPath || location.pathname.startsWith(`${itemPath}/`));
                      return (
                        <Link
                          key={to}
                          to={to}
                          className={sideLinkCls({ isActive })}
                          onClick={() => setMobileOpen(false)}
                          title={collapsed ? label : undefined}
                        >
                          <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                          {!collapsed && <span className="truncate">{label}</span>}
                        </Link>
                      );
                    })}
                  </div>
                )}
              </div>
            );
          })}
          <button
            type="button"
            onClick={out}
            className="mt-2 flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-xs font-medium text-red-300 hover:bg-[#193B5A] hover:text-red-200"
            title={collapsed ? 'Logout' : undefined}
          >
            <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
            {!collapsed && <span>Logout</span>}
          </button>
        </nav>

        <div className="border-t border-white/10 p-3">
          <div className={cn('flex items-center gap-2 rounded-lg bg-[#193B5A] px-3 py-2 text-[11px] font-semibold text-slate-100', collapsed && 'justify-center px-0')}>
            <Shield className="h-4 w-4 shrink-0 text-[#7C3AED]" aria-hidden="true" />
            {!collapsed && (
              <div className="min-w-0">
                <span className="block truncate">Security Department</span>
                <span className="block truncate text-[10px] font-normal text-slate-300">{roleLabel}</span>
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-[#E2E8F0] bg-white/95 px-4 backdrop-blur lg:px-6">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-2 text-[#172B4D] hover:bg-slate-100 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>

          <div className="hidden min-w-0 xl:block">
            <h1 className="truncate text-sm font-bold text-[#10243A]">{pageTitle}</h1>
          </div>

          <form onSubmit={handleSearch} className="relative hidden max-w-sm flex-1 md:block xl:ml-3">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#64748B]" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search security incidents, zones, requests..."
              className="w-full rounded-lg border border-[#E2E8F0] bg-[#F4F7FA] py-2 pl-9 pr-3 text-sm text-[#172B4D] placeholder:text-[#64748B] focus:border-[#7C3AED] focus:bg-white focus:outline-none"
            />
          </form>

          <div className="ml-auto flex items-center gap-2 sm:gap-2.5">
            <Link
              to="/security/incidents"
              className={cn(
                'hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-semibold sm:inline-flex',
                criticalCount > 0
                  ? 'border-red-200 bg-red-50 text-[#DC2626]'
                  : 'border-purple-200 bg-purple-50 text-[#7C3AED]'
              )}
              title="Active security alert indicator"
            >
              <span className={cn('h-2 w-2 rounded-full', criticalCount > 0 ? 'animate-pulse bg-[#DC2626]' : 'bg-[#7C3AED]')} />
              <span>{activeCount} Active</span>
              {criticalCount > 0 && <span>· {criticalCount} Critical</span>}
            </Link>

            <button
              type="button"
              onClick={() => setLang(lang === 'EN' ? 'HI' : lang === 'HI' ? 'MR' : 'EN')}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E2E8F0] px-2.5 py-1.5 text-xs font-semibold text-[#172B4D] hover:bg-slate-50"
              aria-label="Select language"
            >
              <Globe className="h-3.5 w-3.5 text-[#64748B]" />
              {lang}
            </button>

            <Link
              to="/security/notifications"
              className="relative rounded-lg border border-[#E2E8F0] p-2 text-[#172B4D] hover:bg-slate-50"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
            </Link>

            <div className="flex items-center gap-2 border-l border-[#E2E8F0] pl-2 sm:pl-3">
              <Link to="/security/profile" className="hidden text-right sm:block">
                <span className="block text-sm font-semibold leading-tight text-[#172B4D]">{user?.name || 'Security Officer'}</span>
                <span className="block text-[11px] font-medium text-[#64748B]">
                  Security{user?.organization ? ` · ${user.organization}` : ''}
                </span>
              </Link>
              <Button variant="outline" size="sm" onClick={out}>
                <LogOut className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">Logout</span>
              </Button>
            </div>
          </div>
        </header>

        <main id="main" className="mx-auto w-full max-w-[1440px] flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
      <GlobalAegisAssistant />
    </div>
  );
}
