/*
 * New versions of the app. As soon as GitHub published one, it says that here (scripts/release/publish.mjs). Then everybody who has
 * HiveHub open hears it at once, over their line (worker/switchboard.js). So the apps don't have to look for it all the time.
 */
import { answer, no, sent, switchboard } from './talk.js';

const RELEASES = 'https://github.com/bartm6/HiveHub/releases';

/** 0.100 is newer than 0.99. */
export function isNewer(one, other) {
  const [[major, minor], [before, less]] = [one, other].map((version) => version.split('.').map(Number));
  return major === before ? minor > less : major > before;
}

/** POST /newest {version}. Everybody can say that, so it only counts when that version really is on GitHub. */
export async function published(request, env) {
  const version = String((await sent(request))?.version);
  if (!/^\d+\.\d+$/.test(version)) return no(400, 'this is not a version');
  const page = await fetch(`${RELEASES}/download/v${version}/version.json`, { headers: { 'User-Agent': 'HiveHub' } });
  if (!page.ok) return no(409, `GitHub said ${page.status}`);
  await switchboard(env, '/newest', { method: 'POST', body: JSON.stringify(await page.json()) });
  return answer({ version });
}
