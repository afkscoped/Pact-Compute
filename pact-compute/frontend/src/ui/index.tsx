// Small design-system primitives in the shadcn/ui pattern: Tailwind classes + Radix behaviour.
import { forwardRef, useRef, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import * as Menu from '@radix-ui/react-dropdown-menu';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { cva, type VariantProps } from 'class-variance-authority';
import { X } from 'lucide-react';
import { cn } from '../lib/cn';

export const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-[10px] text-[13px] font-semibold transition-all '
  + 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)] disabled:pointer-events-none disabled:opacity-50 '
  + 'active:translate-y-px [&_svg]:shrink-0',
  {
    variants: {
      variant: {
        primary: 'bg-primary text-primary-ink shadow-[0_8px_20px_-12px_var(--primary)] hover:bg-primary-strong',
        secondary: 'border border-border-strong bg-panel-2 text-text hover:bg-raised',
        ghost: 'text-muted hover:bg-raised hover:text-text',
        outline: 'border border-border bg-transparent text-text hover:bg-raised',
        danger: 'bg-danger-soft text-danger border border-[var(--danger-line)] hover:brightness-110',
      },
      size: { sm: 'h-8 px-3', md: 'h-9 px-3.5', lg: 'h-11 px-5 text-sm', icon: 'h-9 w-9 p-0' },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
);

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>;
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, type = 'button', ...props }, ref) =>
  <button ref={ref} type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />);
Button.displayName = 'Button';

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('min-w-0 rounded-card border border-border bg-panel shadow-card', className)} {...props} />;
}

export function Kbd({ children, className }: { children: ReactNode; className?: string }) {
  return <kbd className={cn('inline-flex h-5 min-w-5 items-center justify-center rounded-md border border-border-strong bg-panel-2 px-1.5 font-sans text-[10.5px] font-semibold text-muted', className)}>{children}</kbd>;
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn('animate-shimmer rounded-lg bg-[linear-gradient(90deg,var(--raised),var(--panel-2),var(--raised))] bg-[length:200%_100%]', className)} />;
}

export function PageSkeleton() {
  return <div className="grid gap-4" role="status" aria-live="polite"><span className="sr-only">Loading…</span>
    <Skeleton className="h-9 w-72" /><Skeleton className="h-4 w-[28rem] max-w-full" />
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-24" />)}</div>
    <div className="grid gap-3 lg:grid-cols-2"><Skeleton className="h-64" /><Skeleton className="h-64" /></div>
  </div>;
}

export const Tooltip = ({ label, children, side = 'right' }: { label: string; children: ReactNode; side?: 'top' | 'right' | 'bottom' | 'left' }) =>
  <TooltipPrimitive.Root delayDuration={250}>
    <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
    <TooltipPrimitive.Portal><TooltipPrimitive.Content side={side} sideOffset={8}
      className="z-50 animate-pop-in rounded-md border border-border bg-raised px-2 py-1 text-xs font-medium text-text shadow-card">{label}</TooltipPrimitive.Content></TooltipPrimitive.Portal>
  </TooltipPrimitive.Root>;
export const TooltipProvider = TooltipPrimitive.Provider;

/** A side sheet (Radix Dialog): focus trap, Escape and scroll lock come from Radix. It is opened without a Radix trigger,
 *  so it remembers itself what had the focus and gives it back. */
export function Sheet({ open, onOpenChange, title, children }: { open: boolean; onOpenChange: (open: boolean) => void; title: string; children: ReactNode }) {
  const opener = useRef<HTMLElement | null>(null);
  return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-40 animate-fade-in bg-black/60 backdrop-blur-sm" />
      <DialogPrimitive.Content aria-describedby={undefined} onOpenAutoFocus={() => { opener.current = document.activeElement as HTMLElement | null; }}
        onCloseAutoFocus={event => { event.preventDefault(); opener.current?.focus(); }}
        className="fixed inset-y-0 left-0 z-50 flex w-[272px] max-w-[85vw] flex-col border-r border-border bg-sidebar p-4 shadow-2xl outline-none data-[state=open]:animate-[pop-in_180ms_ease-out]">
        <DialogPrimitive.Title className="sr-only">{title}</DialogPrimitive.Title>
        <DialogPrimitive.Close asChild><Button variant="ghost" size="icon" className="absolute right-3 top-3" aria-label="Close navigation"><X size={18} /></Button></DialogPrimitive.Close>
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}

export const DropdownMenu = Menu.Root;
export const DropdownTrigger = Menu.Trigger;
export function DropdownContent({ children, align = 'end', side = 'bottom' }: { children: ReactNode; align?: 'start' | 'end'; side?: 'top' | 'bottom' }) {
  return <Menu.Portal><Menu.Content align={align} side={side} sideOffset={8}
    className="z-50 min-w-[220px] animate-pop-in rounded-xl border border-border bg-panel p-1.5 text-sm text-text shadow-card">{children}</Menu.Content></Menu.Portal>;
}
export function DropdownItem({ children, onSelect, danger }: { children: ReactNode; onSelect?: () => void; danger?: boolean }) {
  return <Menu.Item onSelect={onSelect}
    className={cn('flex cursor-pointer select-none items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] outline-none data-[highlighted]:bg-raised [&_svg]:text-muted',
      danger && 'text-danger [&_svg]:text-danger')}>{children}</Menu.Item>;
}
export function DropdownLabel({ children }: { children: ReactNode }) {
  return <Menu.Label className="px-2.5 pb-1.5 pt-1 text-xs text-muted">{children}</Menu.Label>;
}
export const DropdownSeparator = () => <Menu.Separator className="my-1 h-px bg-border" />;
