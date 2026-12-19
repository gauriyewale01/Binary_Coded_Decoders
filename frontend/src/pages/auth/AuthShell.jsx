import { Link } from 'react-router-dom';
import { Logo } from '@/components/common/Logo';

export function AuthShell({ title, subtitle, children, footer }) {
  return (
    <div className="flex min-h-screen flex-col items-center bg-surface px-4 py-8">
      <Logo />
      <main id="main" className="panel mt-8 w-full max-w-md p-6">
        <h1 className="text-2xl font-bold">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-700">{subtitle}</p>}
        <div className="mt-5">{children}</div>
      </main>
      <div className="mt-5 text-center text-sm text-slate-700">{footer}</div>
      <Link to="/report" className="mt-6 text-sm font-semibold text-alert-orange underline">Emergency? Report without signing in</Link>
    </div>
  );
}
