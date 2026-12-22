import * as React from 'react';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '../../lib/utils.ts';

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#00D4FF] focus-visible:ring-offset-1 focus-visible:ring-offset-[#080D17] disabled:pointer-events-none disabled:opacity-45',
  {
    variants: {
      variant: {
        default: 'bg-[#00D4FF] text-[#080D17] font-semibold hover:bg-[#33DDFF]',
        secondary: 'bg-[#172235] text-[#F8FAFC] hover:bg-[#1E2D45] border border-[#24344E]',
        outline: 'border border-[#283A57] bg-[#101827] text-[#E2E8F0] hover:bg-[#172235] hover:text-white',
        ghost: 'text-[#94A3B8] hover:bg-[#172235] hover:text-[#F8FAFC]',
        destructive: 'bg-[#EF4444]/15 text-[#F87171] border border-[#EF4444]/30 hover:bg-[#EF4444]/25',
      },
      size: {
        default: 'h-9 px-4 py-2',
        sm: 'h-8 px-3 text-xs',
        lg: 'h-10 px-5',
        icon: 'h-8 w-8',
      },
    },
    defaultVariants: {
      variant: 'default',
      size: 'default',
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, ...props }, ref) => (
    <button
      ref={ref}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  ),
);
Button.displayName = 'Button';

export function Surface({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        'rounded-lg border border-[#1E2D45] bg-[#101827] text-[#F8FAFC]',
        className,
      )}
      {...props}
    />
  );
}

export function FieldLabel({
  className,
  ...props
}: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn('block text-xs font-medium text-[#94A3B8] mb-1.5', className)}
      {...props}
    />
  );
}

export const TextInput = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement>
>(({ className, ...props }, ref) => (
  <input
    ref={ref}
    className={cn(
      'h-9 w-full rounded-md border border-[#283A57] bg-[#0B1220] px-3 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D4FF] focus-visible:border-[#00D4FF] disabled:opacity-50',
      className,
    )}
    {...props}
  />
));
TextInput.displayName = 'TextInput';

export const TextArea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea
    ref={ref}
    className={cn(
      'w-full rounded-md border border-[#283A57] bg-[#0B1220] px-3 py-2.5 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D4FF] focus-visible:border-[#00D4FF] disabled:opacity-50',
      className,
    )}
    {...props}
  />
));
TextArea.displayName = 'TextArea';

export const SelectInput = React.forwardRef<
  HTMLSelectElement,
  React.SelectHTMLAttributes<HTMLSelectElement>
>(({ className, ...props }, ref) => (
  <select
    ref={ref}
    className={cn(
      'h-9 w-full rounded-md border border-[#283A57] bg-[#0B1220] px-2.5 text-sm text-[#F8FAFC] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-[#00D4FF] focus-visible:border-[#00D4FF] disabled:opacity-50',
      className,
    )}
    {...props}
  />
));
SelectInput.displayName = 'SelectInput';

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-md bg-[#172235]', className)} />;
}
