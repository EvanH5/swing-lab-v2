// Checks the built site: every internal link and file must exist. Also lists what is still a placeholder.
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const dist = 'dist';
let bad = 0;
for (const file of readdirSync(dist).filter((f) => f.endsWith('.html'))) {
  const html = readFileSync(join(dist, file), 'utf8');
  const ids = new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]));
  const refs = [...html.matchAll(/\s(?:href|src)="([^"]+)"/g)].map((m) => m[1]);
  for (const m of html.matchAll(/\ssrcset="([^"]+)"/g)) refs.push(...m[1].split(',').map((s) => s.trim().split(' ')[0]));
  for (const ref of new Set(refs)) {
    if (/^(https?:|mailto:|data:)/.test(ref)) continue;
    const [path, hash] = ref.split('#');
    const missing = ref.startsWith('/') || (path && path !== './' ? !existsSync(join(dist, decodeURIComponent(path))) : hash && !ids.has(hash));
    if (missing) { bad += 1; console.error(`BROKEN  ${file}: ${ref}`); }
  }
  const card = html.match(/property="og:image" content="([^"]+)"/)?.[1];
  if (card && !existsSync(join(dist, card.slice(card.indexOf('/_astro/'))))) { bad += 1; console.error(`BROKEN  ${file}: link preview picture ${card}`); }
  const todo = [...html.matchAll(/data-todo="([^"]+)"/g)].map((m) => m[1]);
  if (todo.length) console.log(`\nStill a placeholder in ${file}:\n  - ${[...new Set(todo)].join('\n  - ')}`);
}
// A private GitHub repository answers 404 to visitors.
const page = readFileSync(join(dist, 'index.html'), 'utf8');
for (const url of new Set([...page.matchAll(/href="(https:\/\/github\.com\/[^"]+)"/g)].map((m) => m[1]))) {
  try {
    const { status } = await fetch(url, { signal: AbortSignal.timeout(8000) });
    if (status === 404) console.warn(`\nWARNING  Visitors get "not found" at ${url}. If it is a private repository, make it public.`);
  } catch { console.warn(`\nCould not reach ${url} to check it.`); }
}
if (bad) { console.error(`\n${bad} broken link(s).`); process.exit(1); }
console.log('\nAll internal links and files are present.');
