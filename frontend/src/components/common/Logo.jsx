import { Link } from 'react-router-dom';
import { cn } from '@/utils/cn';

export function LogoMark({ className = 'h-8 w-8' }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
      <path d="M16 2 4 6.5v8.2c0 7.2 5 12.6 12 15.3 7-2.7 12-8.1 12-15.3V6.5z" fill="currentColor" />
      <path d="M16 8.5 10.5 22h3l1-2.6h3l1 2.6h3z" fill="#fff" />
      <circle cx="16" cy="14.6" r="1.4" fill="#D9480F" />
    </svg>
  );
}

export function Logo({ to = '/', dark = false, subtitle = true, className }) {
  return (
    <Link to={to} className={cn('inline-flex items-center gap-2.5', className)} aria-label="AEGIS home">
      <LogoMark className={cn('h-9 w-9', dark ? 'text-white' : 'text-navy-800')} />
      <span className="leading-tight">
        <span className={cn('block text-xl font-bold tracking-wide', dark ? 'text-white' : 'text-navy-900')}>AEGIS</span>
        {subtitle && <span className={cn('hidden text-[11px] sm:block', dark ? 'text-navy-200' : 'text-slate-600')}>Geospatial intelligence for emergency response</span>}
      </span>
    </Link>
  );
}
