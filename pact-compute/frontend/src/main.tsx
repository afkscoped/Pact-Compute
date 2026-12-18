import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, ArrowRight, BarChart3, BookOpen, Boxes, CalendarCheck, CalendarClock, ChevronsUpDown, Coins, Cpu, Database, FileCheck2, FlaskConical, Gauge, GanttChart, GraduationCap, HeartPulse, Home, KeyRound, LayoutDashboard, LayoutGrid, Leaf, LifeBuoy, Lightbulb, ListOrdered, LogOut, Menu, Moon, Network, Play, Plus, Radio, ScanSearch, Search, Server, ShieldAlert, ShieldCheck, Siren, Sparkles, Store, Sun, Users, Wand2, type LucideIcon } from 'lucide-react';
import { Toaster } from 'sonner';
import '@fontsource-variable/inter';
import '@fontsource-variable/jetbrains-mono';
import { AgreementView, Agreements, Capacity, JobView, NewJob, Overview, Queue } from './operations';
import { BookingDetail, Bookings, Exchange } from './exchange';
import { Team, WorkspaceSwitcher } from './team';
import { Incidents } from './incident-queue';
import { ConsumerHome } from './home';
import { api, go, Loading, message, Notice, post, RequestError, RetryNotice, type Config, type Dataset, type Job, type Policy, type Run, type Runner, type User } from './shared';
import { Button, DropdownContent, DropdownItem, DropdownLabel, DropdownMenu, DropdownSeparator, DropdownTrigger, Kbd, PageSkeleton, Sheet, Tooltip, TooltipProvider } from './ui';
import { CommandPalette } from './ui/command-palette';
import { HelpProvider, PlainToggle } from './help/kit';
import { cn } from './lib/cn';
import { describeNotice } from './live';
import { useLiveStatus, useNotices } from './v2';
import { StatusDot } from './ui/kit';
import { homeFor, homeOf, matchNav, mayOpen, navFor, resolveRoute, workspaceFor, workspacesFor, type NavDef, type WorkspaceId } from './workspaces';
import '@xyflow/react/dist/style.css';
import './generated/tailwind.css';

// Heavy pages (graphs, charts) load on demand so the first screen stays small.
const research = () => import('./research');
const Research = lazy(() => research().then(m => ({ default: m.Research })));
const ResearchResult = lazy(() => research().then(m => ({ default: m.ResearchResult })));
const DataSources = lazy(() => research().then(m => ({ default: m.DataSources })));
const Learn = lazy(() => import('./learn').then(m => ({ default: m.Learn })));
const ExplainConsole = lazy(() => import('./explain').then(m => ({ default: m.ExplainConsole })));

const campus = () => import('./campus');
const CampusOverview = lazy(() => campus().then(m => ({ default: m.CampusOverview })));
const PolicyStudio = lazy(() => campus().then(m => ({ default: m.PolicyStudio })));
const AuditLab = lazy(() => campus().then(m => ({ default: m.AuditLab })));
const SimulationLab = lazy(() => campus().then(m => ({ default: m.SimulationLab })));
const StudyResults = lazy(() => campus().then(m => ({ default: m.StudyResults })));
const Credits = lazy(() => import('./credits').then(m => ({ default: m.Credits })));
const PlatformRoute = lazy(() => import('./platform').then(m => ({ default: m.PlatformRoute })));
const CreditChip = lazy(() => import('./credits').then(m => ({ default: m.CreditChip })));
const ComputeHome = lazy(() => import('./compute').then(m => ({ default: m.ComputeHome })));
const ClusterLab = lazy(() => import('./cluster-lab'));
const Images = lazy(() => import('./images'));
const Demo = lazy(() => import('./demo'));
const Checks = lazy(() => import('./checks'));
const RequestWizard = lazy(() => import('./compute').then(m => ({ default: m.RequestWizard })));
const MachinesHome = lazy(() => import('./machines').then(m => ({ default: m.MachinesHome })));
const control = () => import('./control');
const ControlRoom = lazy(() => control().then(m => ({ default: m.ControlRoom })));
const AllocationTimeline = lazy(() => control().then(m => ({ default: m.AllocationTimeline })));
const ClusterBuilder = lazy(() => import('./builder').then(m => ({ default: m.ClusterBuilder })));
const CommandConsole = lazy(() => import('./console').then(m => ({ default: m.CommandConsole })));
const lab = () => import('./lab');
const LabHome = lazy(() => lab().then(m => ({ default: m.LabHome })));
const CarbonPage = lazy(() => lab().then(m => ({ default: m.CarbonPage })));
const CalibrationPage = lazy(() => import('./calibration').then(m => ({ default: m.CalibrationPage })));
const CollusionWatch = lazy(() => import('./collusion').then(m => ({ default: m.CollusionWatch })));
const EvidencePage = lazy(() => import('./evidence').then(m => ({ default: m.EvidencePage })));

type Theme = 'dark' | 'light';
function initialTheme(): Theme {
  try { return localStorage.getItem('pact-theme') === 'light' ? 'light' : 'dark'; } catch { return 'dark'; }
}
document.documentElement.dataset.theme = initialTheme();

function useTheme() {
  const [theme, setTheme] = useState<Theme>(initialTheme());
  function flip() {
    const next: Theme = theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('pact-theme', next); } catch { /* storage unavailable */ }
    setTheme(next);
  }
  return [theme, flip] as const;
}

type NavItem = { path: string; title: string; icon: LucideIcon; group: string };
const ICONS: Record<string, LucideIcon> = {
  home: Home, plus: Plus, boxes: Boxes, calendar: CalendarClock, server: Server, grid: LayoutGrid, gauge: Gauge, timeline: GanttChart,
  heart: HeartPulse, lifebuoy: LifeBuoy, coins: Coins, users: Users, flask: FlaskConical, network: Network, shield: ShieldAlert, leaf: Leaf,
  cap: GraduationCap, wand: Wand2, scan: ScanSearch, siren: Siren, play: Play, chart: BarChart3, database: Database, book: BookOpen, dashboard: LayoutDashboard,
  store: Store, 'calendar-check': CalendarCheck, list: ListOrdered, file: FileCheck2, cpu: Cpu, lightbulb: Lightbulb,
};
const withIcon = (item: NavDef): NavItem => ({ path: item.path, title: item.title, group: item.group, icon: ICONS[item.icon] ?? Activity });

function Brand({ compact = false }: { compact?: boolean }) {
  return <a className="inline-flex items-center gap-2.5 text-[17px] font-bold tracking-[-0.04em] text-text" href="#/" aria-label="PACT Compute home">
    <span className="grid h-8 w-8 place-items-center rounded-[10px] bg-[linear-gradient(135deg,var(--primary),var(--accent))] text-primary-ink shadow-[0_8px_22px_-10px_var(--primary)]"><Activity size={18} strokeWidth={2.7} /></span>
    {!compact && <span>PACT<span className="mx-0.5 font-normal text-muted">/</span>Compute</span>}</a>;
}

const demoAccounts = [
  ['admin', 'operations'], ['demo-producer', 'producer'],
  ['demo-consumer', 'consumer'], ['demo-consumer-2', 'consumer'],
  ['demo-reviewer', 'operations'], ['demo-reviewer-2', 'operations'],
] as const;

function Login({ signIn }: { signIn: (user: User) => void }) {
  const localDemo = ['http://127.0.0.1:8767', 'http://127.0.0.1:8771', 'http://127.0.0.1:8773'].includes(location.origin);
  const [creating, setCreating] = useState(false);
  const [joining, setJoining] = useState(false);
  const [code, setCode] = useState('');
  const [username, setUsername] = useState('');
  const [workspace, setWorkspace] = useState('');
  const [organization, setOrganization] = useState('');
  const [password, setPassword] = useState('');
  const [otp, setOtp] = useState('');
  const [needOtp, setNeedOtp] = useState(false); // the account has MFA: ask for its code
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  function switchMode() {
    const nextCreating = !creating && !joining;
    setJoining(false);
    setCode('');
    setCreating(nextCreating);
    setWorkspace(nextCreating ? 'consumer' : '');
    setUsername('');
    setOrganization('');
    setPassword('');
    setOtp('');
    setNeedOtp(false);
    setError('');
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (joining) {
        const user = await post<User>('/invitations/accept', { code: code.trim(), username, password });
        go('/agreements');
        signIn(user);
      } else if (creating) {
        const user = await post<User>('/accounts', { username, password, organization, role: workspace });
        go('/learn');
        signIn(user);
      } else {
        signIn(await post<User>('/session', { username: username.trim(), password, workspace, code: needOtp ? otp.trim() : undefined }));
      }
    }
    catch (failure) {
      if (failure instanceof RequestError && (failure.code === 'mfa_required' || failure.code === 'mfa_invalid')) setNeedOtp(true);
      setError(message(failure));
    }
    finally { setBusy(false); }
  }
  const features = [
    { icon: Cpu, title: 'Request a GPU in four steps', text: 'Whole GPUs, fractions, MIG slices or gangs, with the price and the expected wait before anything is held.' },
    { icon: ShieldCheck, title: 'Verified compute, metered every 10 s', text: 'Signed receipts, timed GEMM challenges and power physics: only verified GPU time is charged, in credits.' },
    { icon: Wand2, title: 'Rules as automata', text: 'Written policies become monitors; learned behaviour is checked against them, and abuse is surfaced with evidence.' },
  ];
  return <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
    <div className="relative flex flex-col justify-between gap-12 overflow-hidden border-b border-border bg-sidebar p-6 sm:p-10 lg:min-h-screen lg:border-b-0 lg:border-r lg:p-16">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_10%_90%,color-mix(in_srgb,var(--primary)_28%,transparent),transparent_55%),radial-gradient(ellipse_at_95%_5%,color-mix(in_srgb,var(--accent)_16%,transparent),transparent_50%)]" />
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 opacity-[.35] [background-image:linear-gradient(var(--border)_1px,transparent_1px),linear-gradient(90deg,var(--border)_1px,transparent_1px)] [background-size:44px_44px] [mask-image:radial-gradient(ellipse_at_30%_40%,black,transparent_70%)]" />
      <div className="relative"><Brand /></div>
      <div className="relative">
        <span className="inline-flex items-center gap-2 rounded-full border border-primary-line bg-primary-soft px-3 py-1 text-xs font-semibold text-primary"><Sparkles size={13} />Team GPU platform · verified compute</span>
        <h1 className="mt-5 max-w-[14ch] text-[clamp(2.4rem,5vw,4.4rem)] font-semibold leading-[1.02] tracking-[-0.05em]">Pool your team's GPUs. Prove every minute of work.</h1>
        <p className="mt-5 max-w-[46ch] text-[15px] leading-relaxed text-text-2">Lend a GPU or request one, scheduled Run:ai-style with quotas and fair sharing, and every interval checked before it is charged.</p>
        <ul className="mt-9 hidden max-w-xl gap-3 sm:grid">{features.map(({ icon: Icon, title, text }) =>
          <li key={title} className="flex gap-3 rounded-xl border border-border bg-[color-mix(in_srgb,var(--panel)_70%,transparent)] p-3.5 backdrop-blur">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Icon size={17} /></span>
            <div><strong className="block text-[13.5px] font-semibold">{title}</strong><span className="text-[12.5px] text-muted">{text}</span></div></li>)}</ul>
      </div>
      <div className="relative hidden items-center gap-2 text-xs text-muted sm:flex"><ShieldCheck size={15} />Schedule · Meter · Verify · Audit</div>
    </div>
    <main className="grid place-items-center p-5 sm:p-8"><form className="grid w-full max-w-[400px] gap-4 rounded-2xl border border-border bg-panel p-7 shadow-card animate-pop-in" onSubmit={submit} aria-labelledby="login-title">
      <span className="grid h-11 w-11 place-items-center rounded-xl bg-primary-soft text-primary"><KeyRound size={21} /></span>
      <div><h2 id="login-title" className="text-[22px] font-semibold tracking-tight">{joining ? 'Join with an invitation' : creating ? 'Create your account' : 'Welcome back'}</h2>
        <p className="mt-1.5 text-[13px] text-muted">{joining ? 'Enter the code you were sent and choose a username and password. You will join the workspace that invited you.' : creating ? 'Create a workspace to offer GPU capacity or book it for your workloads.' : 'Sign in to the workspace assigned to your account.'}</p></div>
      {joining && <label>Invitation code<input value={code} required minLength={20} maxLength={100} autoComplete="off" spellCheck={false} onChange={event => setCode(event.target.value)} /></label>}
      {localDemo && !creating && !joining && <label>Demo account
        <select value={demoAccounts.find(([name, role]) => name === username && role === workspace)?.[0] ?? ''}
          onChange={event => {
            const account = demoAccounts.find(([name]) => name === event.target.value);
            setUsername(account?.[0] ?? '');
            setWorkspace(account?.[1] ?? '');
            setPassword(''); setOtp(''); setNeedOtp(false); setError('');
          }}>
          <option value="">Enter manually</option>
          {demoAccounts.map(([name]) => <option key={name} value={name}>{name}</option>)}
        </select>
        <small>Choose an account, then paste only its password without quotes or commas.</small>
      </label>}
      {!joining && <label>{creating ? 'Account type' : 'Workspace'}<select value={workspace} required onChange={event => {
        const next = event.target.value;
        setWorkspace(next);
        setError('');
        if (!creating) { setOtp(''); setNeedOtp(false); }
      }}>{!creating && <><option value="" disabled>Select your workspace</option><option value="operations">Operations and research</option></>}
        <option value="producer">Producer (GPU owner)</option><option value="consumer">Consumer (student)</option></select></label>}
      {creating && !joining && <label>Organization name<input value={organization} autoComplete="organization" required maxLength={100}
        onChange={event => setOrganization(event.target.value)} /></label>}
      <div className="grid gap-1.5"><label>Username<input value={username} autoComplete="username" autoCapitalize="none" spellCheck={false}
        required maxLength={64} pattern={creating || joining ? '[a-z][a-z0-9._\\-]{1,63}' : undefined}
        aria-describedby={creating ? 'username-help' : undefined} onChange={event => setUsername(event.target.value)} /></label>
        {creating && <small id="username-help">Use 2–64 lowercase letters, numbers, dots, underscores, or hyphens. Start with a letter.</small>}</div>
      <div className="grid gap-1.5"><label>Password<input key={creating ? 'new' : 'current'} value={password} type="password"
        autoComplete={creating || joining ? 'new-password' : 'current-password'} required minLength={creating || joining ? 12 : undefined} maxLength={200}
        aria-describedby={creating ? 'password-help' : undefined} onChange={event => setPassword(event.target.value)} /></label>
        {creating && <small id="password-help">Use at least 12 characters.</small>}</div>
      {needOtp && !creating && !joining && <label>Authentication code<input value={otp} required autoFocus inputMode="numeric" autoComplete="one-time-code"
        spellCheck={false} maxLength={20} placeholder="6-digit code or a recovery code" onChange={event => setOtp(event.target.value)} /></label>}
      {error && <Notice>{error}</Notice>}
      <Button variant="primary" size="lg" type="submit" disabled={busy} className="justify-between">
        {joining ? (busy ? 'Joining…' : 'Join workspace') : creating ? (busy ? 'Creating account…' : 'Create account') : (busy ? 'Signing in…' : 'Sign in')}<ArrowRight size={17} />
      </Button>
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4 text-[13px] text-muted"><span>{creating ? 'Already have an account?' : 'New to PACT?'}</span>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" disabled={busy} onClick={switchMode}>{creating || joining ? 'Back to sign in' : 'Create account'}</Button>
          {!joining && <Button variant="ghost" size="sm" disabled={busy} onClick={() => { setJoining(true); setCreating(false); setUsername(''); setPassword(''); setError(''); }}>I have an invitation code</Button>}
        </div>
      </div>
    </form></main>
  </div>;
}

type WorkspaceData = { jobs: Job[]; runners: Runner[]; policies: Policy[]; runs: Run[]; datasets: Dataset[]; config: Config };

function NavLinks({ links, current }: { links: NavItem[]; current: string }) {
  const groups = [...new Set(links.map(link => link.group))];
  return <nav aria-label="Primary" className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto pr-1">
    {groups.map(group => <div key={group} className="grid gap-0.5">
      <span className="px-2.5 pb-1.5 text-[10.5px] font-semibold uppercase tracking-[.09em] text-muted">{group}</span>
      {links.filter(link => link.group === group).map(({ path, title, icon: Icon }) => {
        const selected = current === path;
        return <a key={path} href={'#' + path} aria-current={selected ? 'page' : undefined}
          className={cn('group relative flex items-center gap-2.5 rounded-lg px-2.5 py-[7px] text-[13px] font-medium text-muted transition-colors hover:bg-raised hover:text-text',
            selected && 'bg-primary-soft text-text')}>
          {selected && <span aria-hidden="true" className="absolute -left-3 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-primary" />}
          <Icon size={16} className={cn('shrink-0', selected ? 'text-primary' : 'text-muted group-hover:text-text')} /><span className="truncate">{title}</span></a>;
      })}
    </div>)}
  </nav>;
}

function WorkspaceTabs({ role, current, onPick }: { role: string; current: WorkspaceId; onPick: (id: WorkspaceId) => void }) {
  const mine = workspacesFor(role);
  if (mine.length < 2) return null;
  return <div role="tablist" aria-label="Workspaces" className="mb-4 grid gap-1 rounded-xl border border-border bg-panel-2 p-1">
    {mine.map(w => { const Icon = ICONS[w.icon] ?? Activity; const selected = w.id === current;
      return <button key={w.id} type="button" role="tab" aria-selected={selected} onClick={() => onPick(w.id)}
        className={cn('flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition-colors', selected ? 'bg-panel text-text shadow-card' : 'text-muted hover:bg-raised hover:text-text')}>
        <Icon size={16} className={selected ? 'text-primary' : ''} /><span className="min-w-0"><strong className="block text-[12.5px] font-semibold leading-tight">{w.title}</strong>
          {selected && <small className="block truncate text-[10.5px] leading-tight">{w.tagline}</small>}</span></button>; })}
  </div>;
}

function SidebarBody({ user, links, current, onSearch, workspace, onWorkspace }: { user: User; links: NavItem[]; current: string; onSearch: () => void; workspace: WorkspaceId; onWorkspace: (id: WorkspaceId) => void }) {
  return <>
    <div className="mb-5 px-1"><Brand /></div>
    <button type="button" onClick={onSearch} className="mb-4 flex h-9 items-center gap-2 rounded-lg border border-border bg-panel-2 px-2.5 text-left text-[13px] text-muted transition-colors hover:border-border-strong hover:text-text">
      <Search size={15} /><span className="flex-1">Search…</span><Kbd>Ctrl K</Kbd></button>
    <WorkspaceTabs role={user.role} current={workspace} onPick={onWorkspace} />
    <NavLinks links={links} current={current} />
    <div className="mt-3 flex items-center gap-2.5 rounded-xl border border-border bg-panel-2 p-2.5">
      <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Cpu size={16} /></span>
      <div className="min-w-0"><strong className="block truncate text-[12.5px] font-semibold" title={user.organization}>{user.organization}</strong><small className="block text-[11px]">{user.role}</small></div>
    </div>
    <WorkspaceSwitcher user={user} />
  </>;
}

/** The latest live notices (workload changes, alerts, metering) in the top bar; a click opens the thing it is about. */
function LiveTicker() {
  const status = useLiveStatus();
  const notices = useNotices(8);
  const latest = notices[0];
  const [, tick] = useState(0);
  useEffect(() => { const timer = window.setInterval(() => tick(t => t + 1), 5000); return () => window.clearInterval(timer); }, []);
  const age = latest ? Math.max(0, Math.round((Date.now() - latest.at) / 1000)) : 0;
  const href = (topic: string, id: string) => topic === 'alert' ? '#/platform/health' : '#/platform/workloads/' + id;
  return <DropdownMenu>
    <DropdownTrigger asChild>
      <button type="button" aria-label={status === 'live' ? 'Live updates on. Recent events' : 'Live updates off'} className="hidden h-8 max-w-[22rem] items-center gap-2 rounded-full border border-border bg-panel-2 px-3 text-[12px] text-muted transition-colors hover:border-border-strong hover:text-text md:flex">
        <StatusDot tone={status === 'live' ? 'green' : status === 'connecting' ? 'gold' : 'slate'} pulse={status === 'live'} />
        <span className="truncate" aria-live="polite">{latest ? describeNotice(latest) : status === 'live' ? 'Live: waiting for events' : status === 'connecting' ? 'Connecting…' : 'Live updates off (polling)'}</span>
        {latest && <span className="shrink-0 tabular-nums text-muted">{age < 60 ? age + 's' : Math.round(age / 60) + 'm'}</span>}
      </button>
    </DropdownTrigger>
    <DropdownContent>
      <DropdownLabel><span className="flex items-center gap-1.5"><Radio size={13} />Recent live events</span></DropdownLabel>
      {!notices.length ? <div className="px-2.5 py-2 text-[12.5px] text-muted">Nothing yet. Events appear here as they happen.</div>
        : notices.map((n, i) => <DropdownItem key={i} onSelect={() => { location.hash = href(n.topic, n.id).slice(1); }}><span className="truncate">{describeNotice(n)}</span></DropdownItem>)}
    </DropdownContent>
  </DropdownMenu>;
}

function UserMenu({ user, theme, onTheme, signOut, signingOut }: { user: User; theme: Theme; onTheme: () => void; signOut: () => void; signingOut: boolean }) {
  return <DropdownMenu>
    <DropdownTrigger asChild>
      <button type="button" aria-label={'Account menu for ' + user.username} className="flex items-center gap-2 rounded-full border border-border bg-panel-2 py-1 pl-1 pr-2 text-left transition-colors hover:border-border-strong">
        <span className="grid h-7 w-7 place-items-center rounded-full bg-[linear-gradient(135deg,var(--primary),var(--accent))] text-[11px] font-bold text-primary-ink">{user.username.slice(0, 2).toUpperCase()}</span>
        <span className="hidden text-[12.5px] font-semibold md:block">{user.username}</span><ChevronsUpDown size={14} className="hidden text-muted md:block" />
      </button>
    </DropdownTrigger>
    <DropdownContent>
      <DropdownLabel><span className="block text-[13px] font-semibold text-text">{user.username}</span>{user.organization} · {user.role}</DropdownLabel>
      <DropdownSeparator />
      <DropdownItem onSelect={() => { location.hash = '/credits'; }}><Coins size={15} />Credits and ledger</DropdownItem>
      <DropdownItem onSelect={() => { location.hash = '/team'; }}><Users size={15} />Team and invitations</DropdownItem>
      <DropdownItem onSelect={onTheme}>{theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}{theme === 'dark' ? 'Light theme' : 'Dark theme'}</DropdownItem>
      <DropdownSeparator />
      <DropdownItem danger onSelect={signOut}><LogOut size={15} />{signingOut ? 'Signing out…' : 'Sign out'}</DropdownItem>
    </DropdownContent>
  </DropdownMenu>;
}

function Shell({ user, logout }: { user: User; logout: () => Promise<void> }) {
  const [route, setRoute] = useState(location.hash.slice(1) || '/');
  const [mobile, setMobile] = useState(false);
  const [palette, setPalette] = useState(false);
  const [theme, flipTheme] = useTheme();
  const [data, setData] = useState<WorkspaceData | null>(null);
  const [error, setError] = useState('');
  const [signingOut, setSigningOut] = useState(false);
  const [signOutError, setSignOutError] = useState('');
  const [refreshAt, requestRefresh] = useState(0);
  const mainRef = useRef<HTMLElement>(null);
  const [workspace, setWorkspace] = useState<WorkspaceId>(() => workspaceFor(resolveRoute(location.hash.slice(1) || '/', user.role), user.role,
    (() => { try { return (localStorage.getItem('pact-workspace') as WorkspaceId) || undefined; } catch { return undefined; } })()));
  const visibleRoute = resolveRoute(route, user.role);
  const activeWorkspace = workspaceFor(visibleRoute, user.role, workspace);
  const space = workspacesFor(user.role).find(w => w.id === activeWorkspace)!;
  const links = navFor(space, user.role).map(withIcon);
  const allLinks = workspacesFor(user.role).flatMap(w => navFor(w, user.role).map(item => ({ ...withIcon(item), group: w.title })))
    .filter((item, i, list) => list.findIndex(other => other.path === item.path) === i);
  function pickWorkspace(id: WorkspaceId) {
    setWorkspace(id);
    try { localStorage.setItem('pact-workspace', id); } catch { /* storage unavailable */ }
    const target = workspacesFor(user.role).find(w => w.id === id);
    if (target && workspaceFor(visibleRoute, user.role, id) !== id) location.hash = homeOf(target, user.role);
  }
  useEffect(() => { if (activeWorkspace !== workspace) setWorkspace(activeWorkspace); }, [activeWorkspace, workspace]);
  const refresh = () => requestRefresh(value => value + 1);
  async function signOut() {
    setSigningOut(true);
    setSignOutError('');
    try { await logout(); }
    catch (failure) { setSignOutError('Could not sign out. ' + message(failure)); }
    finally { setSigningOut(false); }
  }
  useEffect(() => {
    const onHash = () => { setRoute(location.hash.slice(1) || '/'); setMobile(false); window.scrollTo(0, 0); mainRef.current?.focus({ preventScroll: true }); };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    let current = true;
    let inFlight = false;
    async function reload() {
      if (inFlight) return;
      inFlight = true;
      try {
        const [jobs, runners, policies, runs, datasets, config] = await Promise.all([
          api<Job[]>('/jobs'), api<Runner[]>('/runners'), api<Policy[]>('/policies'), api<Run[]>('/runs'),
          api<Dataset[]>('/datasets'), api<Config>('/config'),
        ]);
        if (current) { setData({ jobs, runners, policies, runs, datasets, config }); setError(''); }
      } catch (failure) { if (current) setError(message(failure)); }
      finally { inFlight = false; }
    }
    void reload();
    const timer = window.setInterval(reload, 4200);
    return () => { current = false; window.clearInterval(timer); };
  }, [refreshAt]);
  const currentDef = matchNav(navFor(space, user.role), visibleRoute);
  const current = (currentDef && withIcon(currentDef)) ?? links[0];
  const route_ = visibleRoute;
  let screen = null;
  // The workspace pages read /api/v2 themselves; the classic pages below share the v1 workspace data.
  if (route_ === '/compute') screen = <ComputeHome role={user.role} />;
  else if (route_ === '/compute/cluster') screen = <ClusterLab />;
  else if (route_ === '/compute/images') screen = <Images />;
  else if (route_ === '/lab/demo') screen = <Demo role={user.role} />;
  else if (route_ === '/lab/checks') screen = <Checks />;
  else if (route_ === '/compute/request') screen = <RequestWizard />;
  else if (route_ === '/machines') screen = <MachinesHome role={user.role} />;
  else if (route_ === '/control') screen = <ControlRoom role={user.role} />;
  else if (route_ === '/control/timeline') screen = <AllocationTimeline />;
  else if (route_ === '/control/builder') screen = <ClusterBuilder role={user.role} />;
  else if (route_ === '/control/console') screen = <CommandConsole role={user.role} />;
  else if (route_ === '/lab') screen = <LabHome role={user.role} />;
  else if (route_ === '/lab/carbon') screen = <CarbonPage />;
  else if (route_ === '/lab/calibration') screen = <CalibrationPage />;
  else if (route_ === '/lab/collusion') screen = <CollusionWatch role={user.role} />;
  else if (route_ === '/lab/evidence') screen = <EvidencePage />;
  else if (route_.startsWith('/platform')) screen = <PlatformRoute route={route_} role={user.role} />;
  else if (data) {
    const { jobs, runners, policies, runs, datasets, config } = data;
    const route = route_;
    const id = route.split('/')[2] || '';
    if (route === '/' || route === '/overview') screen = user.role === 'consumer' ? <ConsumerHome user={user} policies={policies} /> : <Overview {...{ jobs, runners, policies, runs }} />;
    else if (route === '/market') screen = <Exchange {...{ user, runners, policies }} />;
    else if (route === '/bookings') screen = <Bookings />;
    else if (route.startsWith('/bookings/') && id) screen = <BookingDetail key={id} id={id} />;
    else if (route === '/explain' || route.startsWith('/explain/')) screen = <ExplainConsole key={route} context={id} reference={route.split('/')[3]} />;
    else if (route === '/jobs') screen = <Queue exchange={user.role === 'consumer'} />;
    else if (route === '/jobs/new') screen = user.role === 'consumer' ? <Exchange {...{ user, runners, policies }} /> : <NewJob policies={policies} config={config} onChange={refresh} canRevise={['admin', 'reviewer'].includes(user.role)} />;
    else if (route.startsWith('/jobs/') && id) screen = <JobView key={id} id={id} user={user} onChange={refresh} />;
    else if (route === '/agreements') screen = <Agreements policies={policies} config={config} onChange={refresh} canReview={['admin', 'reviewer'].includes(user.role)} />;
    else if (route.startsWith('/agreements/') && id) screen = <AgreementView key={id} id={id} onChange={refresh} />;
    else if (route === '/capacity') screen = <Capacity runners={runners} onChange={refresh} canEnroll={['producer', 'operator', 'admin'].includes(user.role)} />;
    else if (route === '/credits') screen = <Credits user={user} />;
    else if (route === '/team') screen = <Team user={user} />;
    else if (route === '/incidents' && ['admin', 'operator'].includes(user.role)) screen = <Incidents user={user} />;
    else if (route === '/research') screen = <Research {...{ datasets, policies, runs }} onChange={refresh} />;
    else if (route.startsWith('/research/') && id) screen = <ResearchResult key={id} id={id} user={user} />;
    else if (route === '/data') screen = <DataSources datasets={datasets} onChange={refresh} />;
    else if (route === '/learn') screen = <Learn user={user} datasets={datasets} />;
    else if (route === '/campus') screen = <CampusOverview />;
    else if (route === '/campus/policies') screen = <PolicyStudio />;
    else if (route === '/campus/audit') screen = <AuditLab />;
    else if (route === '/campus/simulate') screen = <SimulationLab />;
    else if (route === '/campus/results') screen = <StudyResults />;
    else screen = <Notice>Page unavailable. <a href={'#' + homeFor(user.role)}>Open your home page</a>.</Notice>;
  }
  const online = data?.runners.some(runner => runner.online);
  return <HelpProvider role={user.role}><TooltipProvider><div className="min-h-screen">
    <button type="button" className="skip-link" onClick={() => mainRef.current?.focus()}>Skip to main content</button>
    <aside id="workspace-navigation" className="fixed inset-y-0 left-0 z-20 hidden w-[248px] flex-col border-r border-border bg-sidebar px-3.5 pb-3 pt-5 lg:flex">
      <SidebarBody user={user} links={links} current={current.path} onSearch={() => setPalette(true)} workspace={activeWorkspace} onWorkspace={pickWorkspace} />
      {signOutError && <Notice>{signOutError}</Notice>}

    </aside>
    <Sheet open={mobile} onOpenChange={setMobile} title="Navigation menu">
      <SidebarBody user={user} links={links} current={current.path} onSearch={() => { setMobile(false); setPalette(true); }} workspace={activeWorkspace} onWorkspace={id => { setMobile(false); pickWorkspace(id); }} />
    </Sheet>
    <CommandPalette open={palette} onOpenChange={setPalette} theme={theme} onTheme={flipTheme} onSignOut={() => void signOut()}
      links={allLinks.map(({ path, title, icon, group }) => ({ path, title, icon, group }))} />
    <div className="min-w-0 lg:ml-[248px]">
      <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-3 border-b border-border bg-[color-mix(in_srgb,var(--background)_80%,transparent)] px-4 backdrop-blur-xl sm:px-7">
        <div className="flex min-w-0 items-center gap-2.5 text-[13px] text-muted">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open navigation" aria-haspopup="dialog" aria-expanded={mobile} onClick={() => setMobile(true)}><Menu size={19} /></Button>
          <span className="hidden sm:inline">{space.title}</span><span className="hidden text-border-strong sm:inline">/</span><strong className="truncate font-semibold text-text">{current.title}</strong>
        </div>
        <div className="flex items-center gap-2 sm:gap-3">
          <LiveTicker />
          <PlainToggle />
          <Tooltip label="Search pages and actions (Ctrl K)" side="bottom"><Button variant="ghost" size="icon" aria-label="Open command palette" onClick={() => setPalette(true)}><Search size={17} /></Button></Tooltip>
          {user.role !== 'consumer' && <span className="hidden items-center gap-1.5 whitespace-nowrap text-xs text-muted 2xl:flex"><i className={cn('inline-block h-2 w-2 rounded-full bg-muted', online && 'bg-success shadow-[0_0_10px_var(--success)]')} />{online ? 'GPU connected' : 'GPU offline'}</span>}
          <span className="hidden rounded-md border border-border px-2 py-0.5 font-mono text-[11px] text-muted xl:inline">{data?.config.database ?? 'connecting'}</span>
          {mayOpen('/credits', user.role) && <Suspense fallback={null}><CreditChip /></Suspense>}
          <Tooltip label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} side="bottom"><Button variant="ghost" size="icon" onClick={flipTheme} aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</Button></Tooltip>
          <UserMenu user={user} theme={theme} onTheme={flipTheme} signOut={() => void signOut()} signingOut={signingOut} />
        </div>
      </header>
      <main className="main animate-fade-in" id="main-content" tabIndex={-1} ref={mainRef} key={visibleRoute}>{error && !route_.startsWith('/platform') && !['/compute', '/compute/cluster', '/compute/images', '/lab/checks', '/lab/demo', '/compute/request', '/machines', '/control', '/control/timeline', '/control/builder', '/control/console', '/lab', '/lab/carbon', '/lab/calibration'].includes(route_) && <Notice>{error}</Notice>}<Suspense fallback={<PageSkeleton />}>{!mayOpen(visibleRoute, user.role) ? <Notice>This page is not part of the {user.role} role. Use the menu on the left for the pages you can use; an administrator can change your role on People and access.</Notice> : screen ?? (!error && <PageSkeleton />)}</Suspense></main>
    </div>
    <Toaster theme={theme} position="bottom-right" richColors closeButton toastOptions={{ className: 'font-sans' }} />
  </div></TooltipProvider></HelpProvider>;
}

async function endSession() {
  await api('/session', { method: 'DELETE' });
  const url = new URL(location.href);
  url.searchParams.delete('start');
  url.hash = '';
  history.replaceState(history.state, '', url);
  window.scrollTo(0, 0);
}

function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [launchError, setLaunchError] = useState('');
  useEffect(() => {
    if (new URLSearchParams(location.search).get('start') === 'sign-in') {
      endSession().then(() => setUser(null)).catch(failure => setLaunchError(message(failure)));
    } else {
      api<User>('/session').then(setUser).catch(() => setUser(null));
    }
  }, []);
  async function logout() {
    await endSession();
    setUser(null);
  }
  if (launchError) return <main className="login-right"><div className="login-panel"><RetryNotice onRetry={() => location.reload()}>
    Could not open the sign-in page. {launchError}
  </RetryNotice></div></main>;
  if (user === undefined) return <Loading />;
  return user ? <Shell user={user} logout={logout} /> : <Login signIn={setUser} />;
}

function DemoBanner() {
  const [mode, setMode] = useState('');
  useEffect(() => {
    fetch('/api/health').then(r => r.json()).then(v => setMode(v.demo_profile)).catch(() => {});
  }, []);
  const text = mode === 'replay' ? 'Offline replay · Simulated fleet · Live CPU classifier available after setup' :
    mode === 'independent' ? 'Independent demo · Simulated fleet · Native file jobs require a ready local runner' :
    mode === 'shared' ? 'Shared server · Check job provenance before reporting results' : '';
  return text ? <aside className="bg-primary-soft px-4 py-2 text-center text-sm text-text">{text} · <a className="underline" href="#/lab/evidence">Research replay</a> · <a className="underline" href="#/lab/demo">Demo walkthrough</a></aside> : null;
}

createRoot(document.getElementById('root')!).render(<><DemoBanner /><App /></>);
