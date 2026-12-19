import { Link, Outlet, useNavigate } from 'react-router-dom';
import { ArrowLeft, LogOut } from 'lucide-react';
import { Logo } from '@/components/common/Logo';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/context/AuthContext';
import { homePathFor } from '@/services/authService';

/** Minimal page shell for standalone staff pages such as User Approvals. */
export function StaffStandaloneLayout() {
  const { user, signOut } = useAuth();
  const navigate = useNavigate();
  const home = homePathFor(user);
  const out = async () => {
    await signOut();
    navigate('/department/login');
  };
  return (
    <div className="min-h-screen bg-[#F4F7FA] text-[#172B4D]">
      <header className="flex h-16 items-center gap-3 border-b border-[#E2E8F0] bg-white px-4 lg:px-6">
        <Logo to={home} subtitle={false} />
        <div className="ml-auto flex items-center gap-2">
          <Link to={home}>
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to dashboard
            </Button>
          </Link>
          <span className="hidden text-sm font-semibold sm:inline">{user?.name}</span>
          <Button variant="outline" size="sm" onClick={out}>
            <LogOut className="h-4 w-4" aria-hidden="true" /> Logout
          </Button>
        </div>
      </header>
      <main id="main" className="mx-auto w-full max-w-7xl p-4 lg:p-6">
        <Outlet />
      </main>
    </div>
  );
}
