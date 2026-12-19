import { forwardRef, useId } from 'react';
import { cn } from '@/utils/cn';

const base = 'block w-full rounded-md border bg-white px-3 text-[15px] text-navy-900 placeholder:text-slate-500 focus:border-navy-500 disabled:bg-slate-100';

// Accessible labelled field wrapper. Pass a render function to receive id/aria props.
export function Field({ label, required, hint, error, children, className }) {
  const id = useId();
  const describedBy = [hint && `${id}-hint`, error && `${id}-err`].filter(Boolean).join(' ') || undefined;
  const props = { id, 'aria-describedby': describedBy, 'aria-invalid': error ? true : undefined, 'aria-required': required || undefined };
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1.5 block text-sm font-semibold text-navy-900">
        {label}
        {required ? <span className="ml-1 text-alert-red" aria-hidden="true">*</span> : <span className="ml-1 font-normal text-slate-600">(optional)</span>}
        {required && <span className="sr-only"> (required)</span>}
      </label>
      {children(props)}
      {hint && !error && <p id={`${id}-hint`} className="mt-1.5 text-sm text-slate-600">{hint}</p>}
      {error && <p id={`${id}-err`} role="alert" className="mt-1.5 text-sm font-medium text-alert-red">{error}</p>}
    </div>
  );
}

export const Input = forwardRef(({ className, ...props }, ref) => (
  <input ref={ref} className={cn(base, 'h-11', props['aria-invalid'] ? 'border-alert-red' : 'border-navy-200', className)} {...props} />
));
Input.displayName = 'Input';

export const Textarea = forwardRef(({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(base, 'min-h-[120px] py-2.5', props['aria-invalid'] ? 'border-alert-red' : 'border-navy-200', className)} {...props} />
));
Textarea.displayName = 'Textarea';
