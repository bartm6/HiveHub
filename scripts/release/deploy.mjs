/*
 * npm run deploy: one command that puts the part for Cloudflare there and
 * saves a new version on GitHub. GitHub then makes HiveHub.exe, tries it and
 * publishes it, and every HiveHub finds that update by itself.
 */
import { readFile, rm, stat, writeFile } from 'node:fs/promises';
import { existsSync, readdirSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';
import { join, resolve } from 'node:path';
import * as activity from './activity-log.mjs';
import { VERSION_FILE as VERSION_NAME, parts } from './app-version.mjs';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const VERSION_FILE = join(ROOT, VERSION_NAME);
const ADDRESS = 'https://github.com/bartm6/HiveHub';
const WRANGLER = 'wrangler@4.150.0'; // the program of Cloudflare itself. npm gets it the first time
const CLOUD_FILE = join(ROOT, 'hivehub/cloud.json'); // where the app finds that part
const MAX_NORMAL_GIT_FILE = 95 * 1024 * 1024;
const PATIENCE = 40 * 60; // the most seconds to wait for GitHub
const PAUSE = 10; // seconds between two looks

function invoke(program, args, { capture = false, allowFailure = false, env = {} } = {}) {
  const isWindowsNpm = process.platform === 'win32' && program === 'npm';
  const result = spawnSync(isWindowsNpm ? 'npm.cmd' : program, args, {
    cwd: ROOT,
    env: { ...process.env, ...env },
    stdio: capture ? ['ignore', 'pipe', 'pipe'] : 'inherit',
    encoding: 'utf8',
    shell: isWindowsNpm,
    windowsHide: true,
  });
  if (result.error) throw result.error;
  if (result.status !== 0 && !allowFailure) {
    if (capture) process.stderr.write(result.stderr || '');
    throw new Error(`${program} ${args.join(' ')} failed (exit ${result.status ?? 'unknown'})`);
  }
  return capture
    ? { ok: result.status === 0, output: (result.stdout || '').trim() }
    : { ok: result.status === 0 };
}
function git(...args) {
  return invoke('git', args);
}
function gitText(...args) {
  return invoke('git', args, { capture: true }).output;
}
/** The answer of git, or an empty text when it has none. */
function gitMaybe(...args) {
  return invoke('git', args, { capture: true, allowFailure: true });
}
function npm(...args) {
  return invoke('npm', args);
}
function wrangler(args, env = {}) {
  invoke('npm', ['exec', '--yes', `--package=${WRANGLER}`, '--', 'wrangler', ...args], {
    env: { WRANGLER_SEND_METRICS: 'false', WRANGLER_SEND_ERROR_REPORTS: 'false', ...env },
  });
}

export function normalizedGithubRemote(url) {
  const trimmed = String(url || '').trim();
  const match =
    /^(?:https:\/\/(?:[^@/]+@)?github\.com\/|git@github\.com:)([\w.-]+\/[\w.-]+?)(?:\.git)?\/?$/i.exec(trimmed);
  return match ? match[1].toLowerCase() : null;
}
export function isOwnRepository(url) {
  return normalizedGithubRemote(url) === normalizedGithubRemote(ADDRESS);
}
export function pendingDeployVersion(subject, version) {
  return subject.trim() === `Deploy v${version}`;
}
/** Only a completed, unchanged, current deployment is safe to skip. */
export function alreadyDeployedAndUnchanged({
  version,
  commitSubject,
  tagExistsRemotely,
  tagPointsToHead,
  workingTreeIsClean,
}) {
  return (
    pendingDeployVersion(commitSubject, version) &&
    tagExistsRemotely &&
    tagPointsToHead &&
    workingTreeIsClean
  );
}
export function unsafeStagedPath(path) {
  const name = path.replaceAll('\\', '/').toLowerCase();
  return (
    /(^|\/)(?:\.env(?:\..*)?|\.dev\.vars(?:\..*)?|id_rsa|id_ed25519|credentials(?:\..*)?|secrets?(?:\..*)?|\.npmrc)$/.test(
      name,
    ) ||
    /\.(?:pem|p12|pfx|key|zip|har|exe|log)$/.test(name) ||
    name.startsWith('node_modules/') ||
    name.startsWith('dist/') ||
    name.startsWith('.wrangler/') ||
    name.startsWith('.venv/')
  );
}
/** What the activity log says about the run on GitHub for this commit. Nothing when it's still busy. */
export function resultInLog(text, commit) {
  for (const entry of text.split(/^(?=### )/m)) {
    if (!entry.startsWith('### ') || !entry.includes(`commit ${commit.slice(0, 7)}`)) continue;
    const title = entry.split('\n', 1)[0];
    if (!title.includes('app/')) continue;
    if (/· (?:FAILED|cancelled)\s*$/.test(title)) return { result: 'failed', entry: entry.trim() };
  }
  return null;
}

/** Where Cloudflare put it, from what wrangler wrote down about its deploy. */
export function addressIn(text) {
  for (const line of text.split('\n').filter(Boolean)) {
    const { type, targets } = JSON.parse(line);
    const found = type === 'deploy' && targets?.find((one) => /^https:\/\/[\w.-]+\.workers\.dev$/.test(one));
    if (found) return found;
  }
  return null;
}

/**
 * Asks for the Market, because that makes its tables the first time that the
 * new code runs. So when something is wrong there you hear it now, and not when
 * somebody opens it. Gives what is wrong, or null when it works. Cloudflare
 * needs a moment before the new code is there, and it keeps an answer for some
 * seconds. So this waits first, and the address is another one every time.
 */
export async function wrongWithMarket(address, { tries = 5, pause = 5000 } = {}) {
  let why;
  for (let i = 0; i < tries; i++) {
    await new Promise((done) => setTimeout(done, pause));
    try {
      const said = await fetch(`${address}/market?after=0&try=${crypto.randomUUID()}`, { signal: AbortSignal.timeout(10_000) });
      const words = await said.text();
      if (said.ok && Array.isArray(JSON.parse(words).offers)) return null;
      why = `${said.status} ${words}`;
    } catch (error) {
      why = error.message;
    }
  }
  return why;
}

/**
 * Tables and columns reach the database before the code that needs them, and
 * all of that before anybody can have the new version of the app. Older ones
 * keep using it too. Cloudflare takes every migration only once. The Market
 * makes its own tables, as soon as the new code is there (worker/tables.js).
 */
async function updateCloudflare() {
  wrangler(['d1', 'migrations', 'apply', 'hivehub-userdata', '--remote']);
  const said = join(tmpdir(), `hivehub-${process.pid}.json`);
  try {
    wrangler(['deploy'], { WRANGLER_OUTPUT_FILE_PATH: said });
    const address = addressIn(await readFile(said, 'utf8'));
    if (!address) throw new Error("Cloudflare didn't say where it put HiveHub.");
    const text = `${JSON.stringify({ address }, null, 2)}\n`;
    if (!existsSync(CLOUD_FILE) || (await readFile(CLOUD_FILE, 'utf8')) !== text) await writeFile(CLOUD_FILE, text);
    activity.note(`Put the part for Cloudflare at ${address}`);
    const wrong = await wrongWithMarket(address);
    if (wrong) throw new Error(`The Market doesn't work there: ${wrong}\nYou can see why in the dashboard of Cloudflare, at Workers & Pages > hivehub > Logs.`);
    console.log('The Market works there.');
  } finally {
    await rm(said, { force: true });
  }
}

async function validateStaged() {
  const staged = gitText('diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z')
    .split('\0')
    .filter(Boolean);
  const forbidden = staged.filter(unsafeStagedPath);
  if (forbidden.length)
    throw new Error(
      `Refusing to commit potentially sensitive or generated files:\n${forbidden.join('\n')}`,
    );
  for (const path of staged) {
    let info;
    try {
      info = await stat(join(ROOT, path));
    } catch {
      continue;
    }
    if (info.size > MAX_NORMAL_GIT_FILE) {
      throw new Error(`${path} is larger than 95 MiB, and GitHub doesn't take that.`);
    }
  }
  console.log(`Git: ${staged.length} added/modified file(s) staged for this version.`);
}

/** The first time: turn this folder into your copy of the repository. Nothing that is on GitHub gets lost. */
function connectToGithub() {
  if (!existsSync(join(ROOT, '.git'))) {
    console.log(`First time: connecting this folder to ${ADDRESS}`);
    git('init', '--quiet', '--initial-branch=main');
  }
  if (!gitMaybe('config', '--get', 'remote.origin.url').ok) git('remote', 'add', 'origin', `${ADDRESS}.git`);
  const remote = gitText('config', '--get', 'remote.origin.url');
  if (!isOwnRepository(remote)) {
    throw new Error(`Git origin must point to ${ADDRESS} (found ${remote}).`);
  }
  if (gitMaybe('rev-parse', '--verify', '--quiet', 'HEAD').ok) return;
  // Nothing is saved in this folder yet, so go on from what is on GitHub.
  git('fetch', '--quiet', '--tags', 'origin');
  if (!gitMaybe('rev-parse', '--verify', '--quiet', 'refs/remotes/origin/main').ok) return;
  git('reset', '--quiet', '--mixed', 'origin/main');
  // Files that are only on GitHub, such as a license, come to this folder too.
  const missing = gitText('ls-files', '--deleted', '-z').split('\0').filter(Boolean);
  for (let i = 0; i < missing.length; i += 50) git('checkout', '--quiet', '--', ...missing.slice(i, i + 50));
  gitMaybe('branch', '--quiet', '--set-upstream-to=origin/main', 'main');
}
function ensureGitReady() {
  try {
    gitText('--version');
  } catch {
    throw new Error('Install Git from git-scm.com first.');
  }
  connectToGithub();
  const branch = gitText('branch', '--show-current');
  if (branch !== 'main')
    throw new Error(`Expected Git branch main, currently ${branch || '(detached)'}.`);
  // Catch unset local identity before bumping a version.
  gitText('var', 'GIT_AUTHOR_IDENT');
  gitText('var', 'GIT_COMMITTER_IDENT');
  // GitHub makes the version tags, so ask which ones are there.
  git('fetch', '--quiet', '--force', '--tags', 'origin');
  const newer = gitMaybe('rev-list', '--count', 'HEAD..refs/remotes/origin/main');
  if (newer.ok && Number(newer.output) > 0) {
    throw new Error(
      'GitHub has changes that are not in this folder yet. Get them with: git pull --rebase --autostash',
    );
  }
}
async function readVersion() {
  const { version } = JSON.parse(await readFile(VERSION_FILE, 'utf8'));
  if (!parts(version)) throw new Error(`Invalid version in ${VERSION_NAME}.`);
  return version;
}
function tagExists(tag) {
  return gitText('tag', '--list', tag).split('\n').includes(tag);
}
function commitTitle() {
  return gitMaybe('log', '-1', '--format=%s').output;
}
function isOnGithub() {
  return gitMaybe('merge-base', '--is-ancestor', 'HEAD', 'refs/remotes/origin/main').ok;
}
function workingTreeClean() {
  return !gitText('status', '--porcelain');
}

const pause = (seconds) => new Promise((done) => setTimeout(done, seconds * 1000));
const LOG = 'refs/remotes/origin/activity-log';

/** Did GitHub publish this version, or did that fail? Nothing when it's still busy. */
function lookOnGithub(tag, commit, { alsoInLog = true } = {}) {
  const tagged = gitMaybe('ls-remote', '--tags', 'origin', `refs/tags/${tag}`);
  if (tagged.ok && tagged.output) return { result: 'done' };
  if (!alsoInLog || !gitMaybe('fetch', '--quiet', 'origin', `+refs/heads/activity-log:${LOG}`).ok) return null;
  const months = gitMaybe('ls-tree', '--name-only', LOG, 'log/').output.split('\n');
  for (const month of months.filter((name) => name.endsWith('.md')).sort().slice(-2)) {
    const found = resultInLog(gitMaybe('show', `${LOG}:${month}`).output, commit);
    if (!found) continue;
    // What the step that failed said, so that you don't have to search for it.
    const details = [...found.entry.matchAll(/\(details\/([\w.-]+\.txt)\)/g)].at(-1);
    const said = details ? gitMaybe('show', `${LOG}:log/details/${details[1]}`).output : '';
    return { ...found, said: said.split('\n').slice(-40).join('\n') };
  }
  return null;
}

/** Waits until GitHub made the program. It sets the version tag when everything went well. */
async function waitForGithub(tag, commit, since = Date.now()) {
  const clock = process.stdout.isTTY;
  for (let look = 0; ; look++) {
    const seconds = Math.round((Date.now() - since) / 1000);
    const found = lookOnGithub(tag, commit, { alsoInLog: look % 3 === 0 });
    if (found || seconds > PATIENCE) {
      if (clock) process.stdout.write('\n');
      return found ?? { result: 'busy' };
    }
    if (clock)
      process.stdout.write(`\r  ${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, '0')} s `);
    await pause(PAUSE);
  }
}

async function main() {
  ensureGitReady();
  const version = await readVersion();
  const currentTag = `v${version}`;
  if (pendingDeployVersion(commitTitle(), version) && !tagExists(currentTag) && isOnGithub()) {
    // The last deploy isn't published. Is GitHub still busy with it?
    const commit = gitText('rev-parse', 'HEAD');
    const since = Number(gitText('log', '-1', '--format=%ct')) * 1000;
    if (Date.now() - since < PATIENCE * 1000 && !lookOnGithub(currentTag, commit)) {
      console.log(`GitHub is still busy with ${currentTag}. Waiting for that first.`);
      await waitForGithub(currentTag, commit, since);
    }
    git('fetch', '--quiet', '--force', '--tags', 'origin');
  }
  const isDeployCommit = pendingDeployVersion(commitTitle(), version);
  const pending = isDeployCommit && !tagExists(currentTag);

  console.log('\n[1/6] Check the code');
  npm('run', 'check');

  // Do not create empty versions or publish the same thing twice.
  const published = isDeployCommit && tagExists(currentTag);
  if (
    alreadyDeployedAndUnchanged({
      version,
      commitSubject: commitTitle(),
      tagExistsRemotely: published,
      tagPointsToHead:
        published && gitText('rev-list', '-n', '1', currentTag) === gitText('rev-parse', 'HEAD'),
      workingTreeIsClean: workingTreeClean(),
    })
  ) {
    console.log(`\nNo changes since ${currentTag}, and that version is already published.`);
    console.log('Nothing to do. The version stays the same.');
    return;
  }

  console.log('\n[2/6] Update the part on Cloudflare: your database, and the code that uses it');
  try {
    await updateCloudflare();
  } catch (error) {
    throw new Error(`${error.message}\nNothing is on GitHub yet. Run npm run deploy again when Cloudflare works.`);
  }

  const originalVersionFile = await readFile(VERSION_FILE, 'utf8');
  if (pending) {
    // The last version didn't get published. It keeps its number, also with your changes.
    console.log(`\n[3/6] ${currentTag} isn't published yet, so this tries it again with the same number`);
    npm('run', 'version:next', '--', 'same');
  } else {
    console.log('\n[3/6] Count the version up');
    npm('run', 'version:next');
  }
  const tag = `v${await readVersion()}`;

  console.log('\n[4/6] Save this version on GitHub');
  try {
    if (tagExists(tag)) throw new Error(`Tag ${tag} already exists; not committing.`);
    git('add', '-A'); // .gitignore leaves out what doesn't belong there.
    await validateStaged();
    git('commit', '--quiet', '-m', `Deploy ${tag}`);
  } catch (error) {
    gitMaybe('reset', '--quiet');
    await writeFile(VERSION_FILE, originalVersionFile);
    throw error;
  }
  const commit = gitText('rev-parse', 'HEAD');
  activity.note(`Committed ${tag} (${commit.slice(0, 7)})`);
  git('push', '--quiet', '--set-upstream', 'origin', 'main');
  activity.note(`Pushed ${tag} to GitHub main (${commit.slice(0, 7)})`);

  console.log('\n[5/6] GitHub checks the code, makes HiveHub.exe and tries it (this takes some minutes)');
  console.log(`  You can follow it here: ${ADDRESS}/actions`);
  console.log('  You can also close this window. GitHub finishes it anyway.');
  const { result, entry, said } = await waitForGithub(tag, commit);
  if (result === 'busy') {
    throw new Error(`GitHub isn't done after ${PATIENCE / 60} minutes. Look at ${ADDRESS}/actions`);
  }
  if (result === 'failed') {
    console.error(`\n${entry}\n${said ? `\n${said}\n` : ''}`);
    throw new Error(
      `GitHub couldn't make ${tag}, so nobody got it. After a fix, run npm run deploy again: it keeps this number.`,
    );
  }
  git('fetch', '--quiet', '--force', '--tags', 'origin');
  activity.note(`GitHub published ${tag}`);
  console.log(`\n[6/6] Published: ${ADDRESS}/releases/tag/${tag}`);
  console.log(`Done. Who is logged in sees ${tag} right away, and everybody else within 2 minutes.`);
}

/** Add this deploy to the activity log; a logging problem never fails the deploy. */
function recordDeploy(result) {
  try {
    activity.publish({ source: 'Deploy (npm run deploy)', result });
  } catch (error) {
    console.warn(`Activity log not updated: ${error.message}`);
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  if (!readdirSync(ROOT).includes(VERSION_NAME)) throw new Error('Run this in the folder of HiveHub.');
  activity.start();
  main()
    .then(() => recordDeploy('success'))
    .catch((error) => {
      console.error(`\nDeployment stopped: ${error.message}`);
      process.exitCode = 1;
      activity.note(`Deployment stopped: ${error.message}`);
      recordDeploy('failure');
    });
}
