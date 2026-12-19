import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/context/AuthContext';
import { homePathFor } from '@/services/authService';
import { Spinner } from '@/components/common/Feedback';

// Client-side route guard. It is NOT a security boundary: the backend must enforce roles
// (Cognito groups / JWT claims) on every department endpoint.
export function RequireRole({ role }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="p-8"><Spinner label="Checking your session…" /></div>;
  if (!user) {
    return <Navigate to={role === 'department' ? '/department/login' : '/login'} replace state={{ from: loc.pathname, notice: 'Please sign in to continue.' }} />;
  }
  const allowed = role === 'staff' ? ['department', 'admin'].includes(user.role) : user.role === role;
  if (!allowed) {
    return <Navigate to={homePathFor(user)} replace />;
  }
  return <Outlet />;
}

// Department guard: a layout is available to its own department staff and to the
// Super Admin. Client-side guard only; the backend enforces the same rule.
export function RequireDepartment({ department }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <div className="p-8"><Spinner label="Checking your session…" /></div>;
  if (!user) {
    return <Navigate to="/department/login" replace state={{ from: loc.pathname, notice: 'Please sign in to continue.' }} />;
  }
  const allowed = user.role === 'admin' || (user.role === 'department' && user.department === department);
  if (!allowed) {
    return <Navigate to={homePathFor(user)} replace />;
  }
  return <Outlet />;
}
