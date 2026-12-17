import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { DATA_SOURCES, GLOSSARY, PAGE_HELP, PANEL_HELP, ROLE_GUIDES } from '../src/help/content.ts';
import { navFor, workspacesFor } from '../src/workspaces.ts';

const SRC = new URL('../src/', import.meta.url);
const files = readdirSync(SRC).filter(name => name.endsWith('.tsx')).map(name => ({ name, text: readFileSync(new URL(name, SRC), 'utf8') }));

/** Attributes of every `<Page ...>` or `<Panel ...>` tag, with `{...}` values kept whole (balanced braces). */
function tags(component: 'Page' | 'Panel') {
  const found: { file: string; attrs: Record<string, string> }[] = [];
  for (const { name, text } of files) {
    const opener = new RegExp('<' + component + '\\s', 'g');
    for (let match = opener.exec(text); match; match = opener.exec(text)) {
      const attrs: Record<string, string> = {};
      let i = match.index + component.length + 1;
      while (i < text.length) {
        while (/\s/.test(text[i])) i++;
        if (text[i] === '>' || text.startsWith('/>', i)) break;
        const key = /^[\w-]+/.exec(text.slice(i))![0];
        i += key.length;
        if (text[i] !== '=') { attrs[key] = 'true'; continue; }
        i++;
        const start = i;
        if (text[i] === '"') { i = text.indexOf('"', i + 1) + 1; }
        else {
          let depth = 0;
          do {
            const ch = text[i];
            if (ch === '{') depth++;
            else if (ch === '}') depth--;
            else if (ch === "'" || ch === '"' || ch === '`') i = text.indexOf(ch, i + 1);
            i++;
          } while (depth > 0 && i < text.length);
        }
        attrs[key] = text.slice(start, i);
      }
      found.push({ file: name, attrs });
    }
  }
  return found;
}

function literals(value: string) {
  if (value.startsWith('"')) return [value.slice(1, -1)];
  // String literals that can be shown as the title; values only compared against (role === 'producer') are skipped.
  return [...value.matchAll(/'([^']*)'/g)].filter(m => !/[!=]==\s*$/.test(value.slice(0, m.index))).map(m => m[1]);
}

for (const [component, map] of [['Page', PAGE_HELP], ['Panel', PANEL_HELP]] as const) {
  test(`every ${component} has a plain-English explanation`, () => {
    const missing: string[] = [];
    const all = tags(component);
    assert.ok(all.length > (component === 'Page' ? 15 : 60), 'parser found the ' + component + ' tags');
    for (const { file, attrs } of all) {
      const key = attrs.help ?? attrs.title;
      const names = literals(key ?? '');
      if (!names.length) missing.push(`${file}: ${component} title ${key} is dynamic; pass help="..."`);
      for (const name of names) if (!map[name]) missing.push(`${file}: ${component} "${name}"`);
    }
    assert.deepEqual(missing, []);
  });
}

test('every page explanation has steps and every glossary word used is defined', () => {
  for (const [title, help] of Object.entries(PAGE_HELP)) {
    assert.ok(help.what.length > 20, title);
    assert.ok(Object.values(help.steps).every(list => list && list.length > 0), title);
  }
  const used = [...Object.values(PANEL_HELP).flatMap(help => help.terms ?? [])];
  assert.deepEqual(used.filter(word => !GLOSSARY[word]), []);
});

test('role guides cover every login and link to real pages', () => {
  const routes = new Set(['/', '/market', '/bookings', '/jobs', '/jobs/new', '/agreements', '/capacity', '/credits', '/team', '/incidents',
    '/explain', '/research', '/data', '/learn', '/campus', '/campus/policies', '/campus/audit', '/campus/simulate', '/campus/results',
    '/compute', '/compute/request', '/machines', '/control', '/control/builder', '/platform/fleet', '/platform/workloads', '/platform/health', '/platform/allocations',
    '/platform/usage', '/platform/people', '/platform/integrity']);
  assert.deepEqual(ROLE_GUIDES.map(guide => guide.id).sort(), ['admin', 'auditor', 'consumer', 'operator', 'producer', 'research', 'researcher', 'reviewer']);
  for (const guide of ROLE_GUIDES) for (const step of guide.steps) assert.ok(routes.has(step.to), step.to);
  const main = readFileSync(new URL('main.tsx', SRC), 'utf8');
  for (const route of routes) if (route !== '/jobs/new' && !route.startsWith('/platform/')) assert.ok(main.includes(`'${route}'`), 'main.tsx routes ' + route);
});

test('a guide only sends a role to pages in that role\'s own menu', () => {
  for (const guide of ROLE_GUIDES.filter(g => g.id !== 'research')) {
    const menu = workspacesFor(guide.id).flatMap(w => navFor(w, guide.id)).map(item => item.path);
    assert.ok(menu.length, guide.id + ' is a role');
    for (const step of guide.steps) assert.ok(menu.includes(step.to), `${guide.id}: ${step.title} → ${step.to}`);
  }
});

test('every data source says what is real and how it was used', () => {
  assert.ok(DATA_SOURCES.some(source => source.origin === 'real' && source.name.includes('Alibaba')));
  for (const source of DATA_SOURCES) assert.ok(source.what && source.how && source.where, source.name);
});
