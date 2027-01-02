/* scripts/release/activity-log.mjs
   An append-only record of everything the automation does, kept on the
   activity-log branch of the GitHub repository (never on main):

     log/<year>-<month>.md     one entry per workflow run or deploy
     log/details/<entry>.txt   long texts, such as everything that a failed check said

   A run starts its clock, then steps note what they did (each with its time):
     node scripts/release/activity-log.mjs start
     node scripts/release/activity-log.mjs note "Published v0.05" [--details file]
     node scripts/release/activity-log.mjs finish
   At the end (also after a failure) the run's notes become one entry:
     node scripts/release/activity-log.mjs publish --source "app/publish" --result success

   Entries are only ever added: each publish puts its entry at the top of the
   month file (newest first) and adds new detail files, in a new commit. A run without notes that
   succeeded (a check that found nothing to do) adds no entry; a failure always
   does. */

import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('../../', import.meta.url));
const NOTES_DIR = path.join(ROOT, '.activity');
const NOTES_FILE = path.join(NOTES_DIR, 'notes.jsonl');
const STARTED_FILE = path.join(NOTES_DIR, 'started');

/** When the run began (the first call wins). */
export function start() {
  fs.mkdirSync(NOTES_DIR, { recursive: true });
  if (!fs.existsSync(STARTED_FILE)) fs.writeFileSync(STARTED_FILE, new Date().toISOString());
}

const FINISHED_FILE = path.join(NOTES_DIR, 'finished');

/** When the run's work ended (the log itself is written a little later). */
function finish() {
  fs.mkdirSync(NOTES_DIR, { recursive: true });
  fs.writeFileSync(FINISHED_FILE, new Date().toISOString());
}

function timeFrom(file) {
  if (!fs.existsSync(file)) return null;
  const date = new Date(fs.readFileSync(file, 'utf8').trim());
  return Number.isNaN(date.getTime()) ? null : date;
}

// Times in the log: Amsterdam with UTC alongside.
const ZONE = 'Europe/Amsterdam';
const dateTime = (date) =>
  date.toLocaleString('en-GB', {
    timeZone: ZONE,
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
const clock = (date) => date.toLocaleTimeString('en-GB', { timeZone: ZONE });
const utcClock = (date) => date.toISOString().slice(11, 19);
function duration(ms) {
  const seconds = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = seconds % 60;
  return h ? `${h}h ${m}m ${s}s` : m ? `${m}m ${s}s` : `${s}s`;
}
const BRANCH = 'activity-log';

/** Remember one thing this run did. `detailsFile`: a text file kept with the entry. */
export function note(text, { detailsFile } = {}) {
  fs.mkdirSync(NOTES_DIR, { recursive: true });
  let details = null;
  if (detailsFile) {
    const name = `${Date.now()}-${path.basename(detailsFile)}`;
    fs.copyFileSync(detailsFile, path.join(NOTES_DIR, name));
    details = name;
  }
  fs.appendFileSync(
    NOTES_FILE,
    `${JSON.stringify({ text, details, at: new Date().toISOString() })}\n`,
  );
}

function readNotes() {
  if (!fs.existsSync(NOTES_FILE)) return [];
  return fs
    .readFileSync(NOTES_FILE, 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

// The log branch is always handled in full, also from a sparse checkout (the
// workflows' log job checks out only this script): otherwise git would leave
// the existing log files out of the copy it writes the new entry into.
const FULL_CHECKOUT = ['-c', 'core.sparseCheckout=false', '-c', 'core.sparseCheckoutCone=false'];

function git(args, options = {}) {
  return execFileSync('git', [...FULL_CHECKOUT, ...args], {
    cwd: ROOT,
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
    ...options,
  }).trim();
}

const RESULT_MARK = {
  success: 'succeeded',
  failure: 'FAILED',
  cancelled: 'cancelled',
  skipped: 'skipped',
};
const slug = (text) =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

/** The Markdown of one entry, and the detail files it links to. */
function buildEntry({ source, result, url, mode, notes, stamp, started }) {
  const id = `${stamp.toISOString().replace(/[:.]/g, '-')}-${slug(source)}`;
  const lines = [
    `### ${dateTime(stamp)} · ${source} · ${RESULT_MARK[result] ?? result}`,
    '',
    started
      ? `Started ${clock(started)}, finished ${clock(stamp)} (Amsterdam; ${utcClock(started)}–${utcClock(stamp)} UTC), took ${duration(stamp - started)}`
      : `Finished ${clock(stamp)} (Amsterdam; ${utcClock(stamp)} UTC)`,
  ];
  const context = [
    url ? `[run](${url})` : null,
    mode ? `mode: ${mode}` : null,
    process.env.GITHUB_SHA ? `commit ${process.env.GITHUB_SHA.slice(0, 7)}` : null,
    process.env.GITHUB_ACTOR ? `by ${process.env.GITHUB_ACTOR}` : null,
  ].filter(Boolean);
  if (context.length) lines.push('', context.join(' · '));
  lines.push('');
  const files = [];
  notes.forEach((entry, index) => {
    const at = new Date(entry.at);
    let line = `- ${Number.isNaN(at.getTime()) ? '' : `\`${clock(at)}\` `}${entry.text}`;
    if (entry.details) {
      const name = `${id}-${index + 1}.txt`;
      files.push({ name, from: path.join(NOTES_DIR, entry.details) });
      line += ` ([full list](details/${name}))`;
    }
    lines.push(line);
  });
  if (!notes.length)
    lines.push(
      result === 'success'
        ? '- Nothing changed.'
        : '- No step reported its actions before it stopped.',
    );
  lines.push('', '');
  return { text: lines.join('\n'), files };
}

/** The month file with `entry` added at the top of its entries. No entry is changed or dropped. */
export function withNewEntry(existing, entry, title) {
  const header = `# Activity log, ${title}\n\nTimes are Amsterdam time unless marked UTC. Newest entries are at the top.\n\n`;
  if (existing === null) return header + entry;
  const first = existing.search(/^### /m);
  const entries = first < 0 ? [] : existing.slice(first).split(/^(?=### )/m);
  const before = first < 0 ? existing : existing.slice(0, first);
  // Every entry ends with a blank line, also the one that was last in the file.
  const tidy = entries.map((text) => text.replace(/\n*$/, '\n\n'));
  return before + entry + tidy.join('');
}

function sleep(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

/** Add the entry on top of the newest activity-log branch, retrying when another run pushed first. */
function appendToBranch(entry, stamp, source, result) {
  const month = stamp.toISOString().slice(0, 7);
  for (let attempt = 1; attempt <= 8; attempt++) {
    const work = fs.mkdtempSync(path.join(os.tmpdir(), 'activity-log-'));
    let orphan = null;
    try {
      // Ask whether the branch exists; a failed fetch is an error, not "missing".
      const exists = git(['ls-remote', '--heads', 'origin', BRANCH]).length > 0;
      if (exists) {
        // Workflow checkouts are shallow; a full clone (your PC) stays full.
        const shallow = git(['rev-parse', '--is-shallow-repository']) === 'true';
        git([
          'fetch',
          '--quiet',
          ...(shallow ? ['--depth=1'] : []),
          'origin',
          `+refs/heads/${BRANCH}:refs/remotes/origin/${BRANCH}`,
        ]);
        git(['worktree', 'add', '--quiet', '--detach', work, `origin/${BRANCH}`]);
      } else {
        // The very first entry starts the branch, with no files from main,
        // on a temporary local branch that is removed afterwards.
        orphan = `${BRANCH}-new-${process.pid}-${attempt}`;
        git(['worktree', 'add', '--quiet', '--detach', work]);
        git(['checkout', '--quiet', '--orphan', orphan], { cwd: work });
        git(['rm', '-r', '-q', '--cached', '.'], { cwd: work });
        for (const name of fs.readdirSync(work)) {
          if (name !== '.git') fs.rmSync(path.join(work, name), { recursive: true, force: true });
        }
      }
      if (exists) {
        // Never write on top of a copy that misses files of the branch.
        const tracked = git(['ls-tree', '-r', '--name-only', 'HEAD'], { cwd: work })
          .split('\n')
          .filter(Boolean);
        const absent = tracked.filter((file) => !fs.existsSync(path.join(work, file)));
        if (absent.length) {
          throw Object.assign(
            new Error(
              `The copy of ${BRANCH} misses ${absent.length} file(s), e.g. ${absent[0]}; nothing written`,
            ),
            { final: true },
          );
        }
      }
      const logDir = path.join(work, 'log');
      fs.mkdirSync(path.join(logDir, 'details'), { recursive: true });
      const monthFile = path.join(logDir, `${month}.md`);
      const title = stamp.toLocaleString('en-GB', {
        month: 'long',
        year: 'numeric',
        timeZone: 'UTC',
      });
      fs.writeFileSync(
        monthFile,
        withNewEntry(fs.existsSync(monthFile) ? fs.readFileSync(monthFile, 'utf8') : null, entry.text, title),
      );
      for (const file of entry.files)
        fs.copyFileSync(file.from, path.join(logDir, 'details', file.name));
      git(['add', 'log'], { cwd: work });
      const identity = process.env.GITHUB_ACTIONS
        ? [
            '-c',
            'user.name=github-actions[bot]',
            '-c',
            'user.email=41898729+github-actions[bot]@users.noreply.github.com',
          ]
        : [];
      git(
        [...identity, 'commit', '--quiet', '-m', `Log: ${source} ${RESULT_MARK[result] ?? result}`],
        { cwd: work },
      );
      git(['push', '--quiet', 'origin', `HEAD:refs/heads/${BRANCH}`], { cwd: work });
      return;
    } catch (error) {
      if (attempt === 8 || error.final) throw error;
      // Another run added an entry at the same moment: start again from it.
      sleep(1000 * attempt + Math.floor(Math.random() * 1000));
    } finally {
      try {
        git(['worktree', 'remove', '--force', work]);
      } catch {
        fs.rmSync(work, { recursive: true, force: true });
      }
      if (orphan) {
        try {
          git(['branch', '-D', orphan]);
        } catch {
          // Never created.
        }
      }
    }
  }
}

/** Write this run's notes as one entry. Returns false when there was nothing to log. */
export function publish({ source, result, url, mode }) {
  const notes = readNotes();
  if (!notes.length && result === 'success') {
    console.log('Activity log: nothing happened, no entry.');
    return false;
  }
  const stamp = timeFrom(FINISHED_FILE) ?? new Date();
  const started = timeFrom(STARTED_FILE);
  const entry = buildEntry({ source, result, url, mode, notes, stamp, started });
  appendToBranch(entry, stamp, source, result);
  fs.rmSync(NOTES_DIR, { recursive: true, force: true });
  console.log(`Activity log: entry added to ${BRANCH}/log/${stamp.toISOString().slice(0, 7)}.md`);
  return true;
}

function parseOptions(argv) {
  const options = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue;
    options[argv[i].slice(2)] = argv[i + 1];
    i++;
  }
  return options;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [command, ...rest] = process.argv.slice(2);
  if (command === 'start') {
    start();
  } else if (command === 'finish') {
    finish();
  } else if (command === 'note') {
    const text = rest[0];
    if (!text || text.startsWith('--'))
      throw new Error('Usage: note "<what happened>" [--details <file>]');
    const options = parseOptions(rest.slice(1));
    note(text, { detailsFile: options.details });
  } else if (command === 'publish') {
    const options = parseOptions(rest);
    if (!options.source || !options.result)
      throw new Error('Usage: publish --source <name> --result <result>');
    publish(options);
  } else {
    throw new Error(
      'Usage: activity-log.mjs start | finish | note "<text>" [--details file] | publish --source <name> --result <result>',
    );
  }
}
