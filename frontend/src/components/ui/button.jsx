import { forwardRef } from 'react';
import { cva } from 'class-variance-authority';
import { Loader2 } from 'lucide-react';
import { cn } from '@/utils/cn';

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-md font-semibold transition-colors disabled:opacity-60 disabled:cursor-not-allowed whitespace-nowrap',
  {
    variants: {
      variant: {
        primary: 'bg-navy-800 text-white hover:bg-navy-700',
        emergency: 'bg-alert-orange text-white hover:bg-[#BF3F0A]',
        danger: 'bg-alert-red text-white hover:bg-[#A82222]',
        outline: 'border border-navy-300 bg-white text-navy-800 hover:bg-navy-50',
        ghost: 'text-navy-800 hover:bg-navy-50',
        onDark: 'bg-white text-navy-900 hover:bg-navy-50',
        outlineOnDark: 'border border-white/50 text-white hover:bg-white/10',
      },
      size: { sm: 'h-9 px-3 text-sm', md: 'h-11 px-4 text-[15px]', lg: 'h-14 px-6 text-base' },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
);

export const Button = forwardRef(({ className, variant, size, loading, children, disabled, type = 'button', ...props }, ref) => (
  <button ref={ref} type={type} disabled={disabled || loading} className={cn(buttonVariants({ variant, size }), className)} {...props}>
    {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
    {children}
  </button>
));
Button.displayName = 'Button';
export { buttonVariants };
