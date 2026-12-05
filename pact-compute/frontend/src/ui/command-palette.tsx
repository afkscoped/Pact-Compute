import { useEffect, type ComponentType } from 'react';
import { Command } from 'cmdk';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { CornerDownLeft, LogOut, Moon, Search, Sun } from 'lucide-react';
import { Kbd } from './index';

export type PaletteLink = { path: string; title: string; icon: ComponentType<{ size?: number }>; group: string };

/** Ctrl+K / Cmd+K navigation and actions (cmdk inside a Radix dialog). */
export function CommandPalette({ open, onOpenChange, links, theme, onTheme, onSignOut }: {
  open: boolean; onOpenChange: (open: boolean) => void; links: PaletteLink[];
  theme: 'dark' | 'light'; onTheme: () => void; onSignOut: () => void;
}) {
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) { event.preventDefault(); onOpenChange(!open); }
    };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [open, onOpenChange]);
  const groups = [...new Set(links.map(link => link.group))];
  const run = (action: () => void) => { onOpenChange(false); action(); };
  const item = 'flex cursor-pointer select-none items-center gap-3 rounded-lg px-3 py-2.5 text-[13.5px] text-text-2 outline-none data-[selected=true]:bg-primary-soft data-[selected=true]:text-text [&_svg]:text-muted data-[selected=true]:[&_svg]:text-primary';
  const heading = '[&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pb-1.5 [&_[cmdk-group-heading]]:pt-3 [&_[cmdk-group-heading]]:text-[11px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-muted';
  return <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-50 animate-fade-in bg-black/55 backdrop-blur-sm" />
      <DialogPrimitive.Content aria-describedby={undefined}
        className="fixed left-1/2 top-[14vh] z-50 w-[min(620px,calc(100vw-24px))] -translate-x-1/2 animate-pop-in overflow-hidden rounded-2xl border border-border-strong bg-panel shadow-[0_30px_80px_-20px_rgba(0,0,0,.7)]">
        <DialogPrimitive.Title className="sr-only">Command palette</DialogPrimitive.Title>
        <Command label="Command palette" loop>
          <div className="flex items-center gap-3 border-b border-border px-4">
            <Search size={17} className="text-muted" />
            <Command.Input autoFocus placeholder="Jump to a page or run an action…"
              className="h-14 w-full !border-0 !bg-transparent !p-0 text-[15px] text-text !shadow-none outline-none placeholder:text-muted focus-visible:!outline-none" />
            <Kbd>Esc</Kbd>
          </div>
          <Command.List className={'max-h-[min(420px,60vh)] overflow-y-auto p-2 ' + heading}>
            <Command.Empty className="px-3 py-8 text-center text-sm text-muted">No matching page.</Command.Empty>
            {groups.map(group => <Command.Group key={group} heading={group}>
              {links.filter(link => link.group === group).map(({ path, title, icon: Icon }) =>
                <Command.Item key={path} value={group + ' ' + title} onSelect={() => run(() => { location.hash = path; })} className={item}>
                  <Icon size={16} /><span className="flex-1">{title}</span><CornerDownLeft size={13} className="opacity-0 [[data-selected=true]_&]:opacity-100" />
                </Command.Item>)}
            </Command.Group>)}
            <Command.Group heading="Actions">
              <Command.Item value="toggle theme dark light" onSelect={() => run(onTheme)} className={item}>
                {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}<span>Switch to {theme === 'dark' ? 'light' : 'dark'} theme</span></Command.Item>
              <Command.Item value="sign out log out" onSelect={() => run(onSignOut)} className={item}><LogOut size={16} /><span>Sign out</span></Command.Item>
            </Command.Group>
          </Command.List>
          <div className="flex items-center gap-4 border-t border-border px-4 py-2.5 text-[11.5px] text-muted">
            <span className="flex items-center gap-1.5"><Kbd>↑</Kbd><Kbd>↓</Kbd> move</span>
            <span className="flex items-center gap-1.5"><Kbd>↵</Kbd> open</span>
            <span className="ml-auto flex items-center gap-1.5"><Kbd>Ctrl</Kbd><Kbd>K</Kbd> toggle</span>
          </div>
        </Command>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  </DialogPrimitive.Root>;
}
