// The console's four workspaces, chosen by role (redesign plan v3 §4). Pure data and functions, so `node --test` covers
// them: which workspaces a role has, where it lands, which pages each workspace lists, and which workspace a route is in.
// Existing routes are kept, so links in help, guides, toasts and bookmarks still work.

export type WorkspaceId = 'compute' | 'machines' | 'control' | 'lab';
export type NavDef = { path: string; title: string; icon: string; group: string; roles?: string[]; hide?: string[] };
export type WorkspaceDef = { id: WorkspaceId; title: string; tagline: string; icon: string; home: string; roles: string[]; items: NavDef[] };

export const READ_ALL = ['admin', 'operator', 'auditor'];
const ALL = ['admin', 'operator', 'auditor', 'researcher', 'consumer', 'submitter', 'producer', 'reviewer'];
const PARTICIPANTS = ['producer', 'consumer'];
// Least privilege in the menu: research pages for people who study the platform, the classic exchange for its
// participants and reviewers. The server enforces data access separately (tests/v2_policy.py).
const RESEARCH = ['admin', 'operator', 'auditor', 'researcher', 'reviewer'];
const EXCHANGE = ['admin', 'operator', 'producer', 'consumer', 'submitter', 'reviewer'];

export const WORKSPACES: WorkspaceDef[] = [
  {
    id: 'compute', title: 'My compute', tagline: 'Request GPUs, follow your jobs', icon: 'cpu', home: '/compute',
    roles: ['admin', 'operator', 'researcher', 'consumer', 'submitter'],
    items: [
      { path: '/compute', title: 'Overview', icon: 'home', group: 'My compute' },
      { path: '/compute/cluster', title: 'Cluster and slicing', icon: 'grid', group: 'My compute' },
      { path: '/compute/images', title: 'Private images', icon: 'file', group: 'My compute' },
      { path: '/compute/request', title: 'Request a GPU', icon: 'plus', group: 'My compute' },
      { path: '/platform/workloads', title: 'Workloads', icon: 'boxes', group: 'My compute' },
      { path: '/platform/allocations', title: 'Grants and quotas', icon: 'calendar', group: 'My compute' },
      { path: '/platform/agreements', title: 'Contract agreements', icon: 'file', group: 'My compute' },
    ],
  },
  {
    id: 'machines', title: 'My machines', tagline: 'Lend your GPUs, see what they earn', icon: 'server', home: '/machines',
    roles: ['admin', 'operator', 'producer'],
    items: [
      { path: '/machines', title: 'My GPUs', icon: 'server', group: 'My machines' },
      { path: '/platform/fleet', title: 'Whole fleet', icon: 'grid', group: 'My machines' },
      { path: '/platform/agreements', title: 'Offers and agreements', icon: 'file', group: 'My machines' },
    ],
  },
  {
    id: 'control', title: 'Control room', tagline: 'Fleet, queues, people, alerts', icon: 'gauge', home: '/control',
    roles: READ_ALL,
    items: [
      { path: '/control', title: 'Control room', icon: 'gauge', group: 'Operate' },
      { path: '/control/timeline', title: 'Allocation timeline', icon: 'timeline', group: 'Operate' },
      { path: '/platform/fleet', title: 'GPU fleet', icon: 'server', group: 'Operate' },
      { path: '/control/builder', title: 'Cluster builder', icon: 'network', group: 'Operate', roles: ['admin', 'operator'] },
      { path: '/control/console', title: 'Command console', icon: 'list', group: 'Operate', roles: ['admin'] },
      { path: '/platform/workloads', title: 'Workloads', icon: 'boxes', group: 'Operate' },
      { path: '/platform/health', title: 'Alerts and health', icon: 'heart', group: 'Operate' },
      { path: '/incidents', title: 'Incidents', icon: 'lifebuoy', group: 'Operate', roles: ['admin', 'operator'] },
      { path: '/platform/scheduler', title: 'Scheduler internals', icon: 'network', group: 'Operate' },
      { path: '/platform/allocations', title: 'Quotas and grants', icon: 'calendar', group: 'Govern' },
      { path: '/platform/reputation', title: 'GPU reputation', icon: 'shield', group: 'Govern' },
      { path: '/platform/usage', title: 'Usage and budgets', icon: 'coins', group: 'Govern' },
      { path: '/platform/agreements', title: 'Contract agreements', icon: 'file', group: 'Govern' },
      { path: '/platform/people', title: 'People and access', icon: 'users', group: 'Govern' },
      { path: '/team', title: 'Team and invitations', icon: 'users', group: 'Govern', roles: ['admin', 'operator'] },
    ],
  },
  {
    id: 'lab', title: 'Lab', tagline: 'Research, simulation, the classic exchange', icon: 'flask', home: '/lab',
    roles: ALL,
    items: [
      { path: '/lab', title: 'Lab home', icon: 'flask', group: 'Research', roles: RESEARCH },
      { path: '/lab/evidence', title: 'Four objectives and results', icon: 'chart', group: 'Research', roles: RESEARCH },
      { path: '/lab/demo', title: 'Demo walkthrough', icon: 'chart', group: 'Research', roles: RESEARCH },
      { path: '/lab/checks', title: 'Checks and studies', icon: 'scan', group: 'Research', roles: RESEARCH },
      { path: '/platform/twin', title: 'Digital twin', icon: 'network', group: 'Research', roles: READ_ALL },
      { path: '/platform/twin3d', title: '3D digital twin', icon: 'boxes', group: 'Research', roles: [...READ_ALL, 'researcher'] },
      { path: '/platform/integrity', title: 'Integrity', icon: 'shield', group: 'Research', roles: ['admin', 'auditor'] },
      { path: '/platform/scheduler', title: 'Scheduler internals', icon: 'network', group: 'Research', roles: [...READ_ALL, 'researcher'] },
      { path: '/platform/reputation', title: 'GPU reputation', icon: 'shield', group: 'Research', roles: [...READ_ALL, 'researcher'] },
      { path: '/lab/carbon', title: 'Energy and carbon', icon: 'leaf', group: 'Research', roles: RESEARCH },
      { path: '/lab/calibration', title: 'Why these simulated numbers', icon: 'gauge', group: 'Research', roles: RESEARCH },
      { path: '/campus', title: 'Campus overview', icon: 'cap', group: 'Automata research', roles: RESEARCH },
      { path: '/campus/policies', title: 'Policy studio', icon: 'wand', group: 'Automata research', roles: RESEARCH },
      { path: '/campus/audit', title: 'Audit lab', icon: 'scan', group: 'Automata research', roles: RESEARCH },
      { path: '/campus/simulate', title: 'Simulation lab', icon: 'play', group: 'Automata research', roles: RESEARCH },
      { path: '/lab/collusion', title: 'Live collusion watch', icon: 'siren', group: 'Automata research', roles: RESEARCH },
      { path: '/campus/results', title: 'Study results', icon: 'chart', group: 'Automata research', roles: RESEARCH },
      { path: '/research', title: 'Research Lab', icon: 'flask', group: 'Experiments', roles: RESEARCH },
      { path: '/data', title: 'Data sources', icon: 'database', group: 'Experiments', roles: RESEARCH },
      { path: '/explain', title: 'Explainable AI', icon: 'book', group: 'Experiments' },
      { path: '/overview', title: 'Exchange overview', icon: 'dashboard', group: 'Classic exchange', roles: EXCHANGE, hide: ['producer'] },
      { path: '/market', title: 'GPU exchange', icon: 'store', group: 'Classic exchange', roles: EXCHANGE },
      { path: '/bookings', title: 'Bookings', icon: 'calendar-check', group: 'Classic exchange', roles: EXCHANGE },
      { path: '/jobs', title: 'Job queue', icon: 'list', group: 'Classic exchange', roles: EXCHANGE, hide: ['producer'] },
      { path: '/agreements', title: 'Agreements', icon: 'file', group: 'Classic exchange', roles: EXCHANGE, hide: ['producer'] },
      { path: '/capacity', title: 'Compute capacity', icon: 'cpu', group: 'Classic exchange', roles: ['admin', 'operator', 'producer'] },
      { path: '/credits', title: 'Credits', icon: 'coins', group: 'Classic exchange', roles: EXCHANGE },
      { path: '/team', title: 'Team', icon: 'users', group: 'Classic exchange', roles: EXCHANGE, hide: ['admin', 'operator'] },
      { path: '/learn', title: 'Learn', icon: 'lightbulb', group: 'Help' },
    ],
  },
];

export function workspacesFor(role: string): WorkspaceDef[] {
  return WORKSPACES.filter(w => w.roles.includes(role));
}

export function homeFor(role: string): string {
  if (READ_ALL.includes(role)) return '/control';
  if (role === 'producer') return '/machines';
  if (role === 'reviewer') return '/lab';
  return '/compute';
}

/** Whether a role may open a route at all: some workspace of the role lists it. Routes no workspace lists (detail pages
 *  such as a booking) stay open; the server still checks the data. */
export function mayOpen(route: string, role: string): boolean {
  const anyone = WORKSPACES.some(w => matchNav(w.items, route));
  return !anyone || workspacesFor(role).some(w => !!matchNav(navFor(w, role), route));
}

/** Where a workspace opens for a role: its home page if the role may open it, else the first page the role is listed for
 *  (Lab home is for research roles; a consumer's Lab opens on Explainable AI). */
export function homeOf(workspace: WorkspaceDef, role: string): string {
  const items = navFor(workspace, role);
  return items.some(item => item.path === workspace.home) ? workspace.home : (items[0]?.path ?? homeFor(role));
}

export function navFor(workspace: WorkspaceDef, role: string): NavDef[] {
  return workspace.items.filter(item => (!item.roles || item.roles.includes(role)) && !(item.hide ?? []).includes(role));
}

/** The nav entry a route belongs to: the exact path, else the longest path it is under (`/platform/workloads/<id>`). */
export function matchNav(items: NavDef[], route: string): NavDef | undefined {
  const exact = items.find(item => item.path === route);
  if (exact) return exact;
  return items.filter(item => route.startsWith(item.path + '/')).sort((a, b) => b.path.length - a.path.length)[0];
}

/** Which workspace shows a route: the current one if it lists the route, else the first of the role's workspaces that
 *  does, else the current one (pages outside every list, such as a booking detail, keep the sidebar where it was). */
export function workspaceFor(route: string, role: string, current?: WorkspaceId): WorkspaceId {
  const mine = workspacesFor(role);
  const fallback = current && mine.some(w => w.id === current) ? current : (mine.find(w => w.home === homeFor(role)) ?? mine[0]).id;
  const lists = (w: WorkspaceDef) => !!matchNav(navFor(w, role), route);
  const here = mine.find(w => w.id === current);
  if (here && lists(here)) return here.id;
  return (mine.find(lists) ?? mine.find(w => w.id === fallback)!).id;
}

/** The route to show: `/` means the role's home workspace. */
export function resolveRoute(route: string, role: string): string {
  return route === '/' || route === '' ? homeFor(role) : route;
}
