import { AlertTriangle, CheckCircle2, Info, XOctagon } from 'lucide-react';
import { cn } from '@/utils/cn';

const styles = {
  info: { box: 'border-blue-200 bg-blue-50 text-blue-900', icon: Info },
  warning: { box: 'border-amber-300 bg-amber-50 text-amber-900', icon: AlertTriangle },
  error: { box: 'border-red-300 bg-red-50 text-red-900', icon: XOctagon },
  success: { box: 'border-green-300 bg-green-50 text-green-900', icon: CheckCircle2 },
};

export function Alert({ variant = 'info', title, children, className, action }) {
  const { box, icon: Icon } = styles[variant];
  return (
    <div role={variant === 'error' ? 'alert' : 'status'} className={cn('flex gap-3 rounded-md border p-3.5 text-sm', box, className)}>
      <Icon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className={title ? 'mt-0.5' : ''}>{children}</div>}
      </div>
      {action}
    </div>
  );
}
