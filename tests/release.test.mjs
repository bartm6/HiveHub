/* The scripts behind npm run deploy and npm run return. */
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { withNewEntry } from '../scripts/release/activity-log.mjs';
import { getAppVersion, nextVersion, parts } from '../scripts/release/app-version.mjs';
import {
  addressIn,
  alreadyDeployedAndUnchanged,
  isOwnRepository,
  normalizedGithubRemote,
  pendingDeployVersion,
  resultInLog,
  unsafeStagedPath,
  wrongWithMarket,
} from '../scripts/release/deploy.mjs';
import { describe, tellCloudflare } from '../scripts/release/publish.mjs';
import { NEWEST, chooseTag, sortedVersionTags } from '../scripts/release/return-version.mjs';

test('the version counts up and never becomes 1 by itself', () => {
  const next = { '0.01': '0.02', '0.09': '0.10', '0.10': '0.11', '0.99': '0.100', '0.100': '0.101', '1.00': '1.01' };
  for (const [version, expected] of Object.entries(next)) assert.equal(nextVersion(version), expected);
  for (const wrong of ['', '1', 'v', '0.1.2', null]) assert.equal(parts(wrong), null);
  assert.throws(() => nextVersion('new'));
});

test('app-version.json has a version and a date', async () => {
  const { version, updatedAt, revision, fileCount } = await getAppVersion();
  assert.ok(parts(version));
  assert.ok(new Date(updatedAt) > new Date('2026-12-01'));
  assert.match(revision, /^[0-9a-f]{8}$/);
  assert.ok(fileCount > 100);
});

test('only the own repository counts', () => {
  for (const url of [
    'https://github.com/bartm6/HiveHub',
    'https://github.com/bartm6/HiveHub.git',
    'https://bartm6@github.com/bartm6/HiveHub.git',
    'git@github.com:bartm6/HiveHub.git',
  ]) {
    assert.equal(normalizedGithubRemote(url), 'bartm6/hivehub');
    assert.ok(isOwnRepository(url), url);
  }
  assert.equal(normalizedGithubRemote('https://example.com/bartm6/HiveHub'), null);
  for (const url of ['https://github.com/bartm6/website', 'https://github.com/other/HiveHub', '']) assert.ok(!isOwnRepository(url));
});

test('private and generated files never go to GitHub', () => {
  for (const path of ['.env', 'a/.env.local', 'dist/HiveHub.exe', 'HiveHub.zip', '.venv/x.py', 'secrets.json', 'log.log', 'a\\b.pem', '.wrangler/state/x', '.dev.vars']) {
    assert.ok(unsafeStagedPath(path), path);
  }
  for (const path of ['hivehub/window.py', 'macros/Read my hive.txt', 'build/icon.ico', '.github/workflows/publish.yml']) {
    assert.ok(!unsafeStagedPath(path), path);
  }
});

test('the tests that open HiveHub only run on GitHub', () => {
  const file = fileURLToPath(new URL('../scripts/release/python.mjs', import.meta.url));
  for (const task of ['lint', 'test']) {
    const { status, stdout } = spawnSync(process.execPath, [file, task], { env: { ...process.env, GITHUB_ACTIONS: '' }, encoding: 'utf8' });
    assert.equal(status, 0);
    assert.match(stdout, new RegExp(`GitHub does "${task}"`));
  }
});

test('a test that goes wrong gets one more try', { skip: process.platform === 'win32' && 'GitHub does this on Linux' }, async () => {
  const file = fileURLToPath(new URL('../scripts/release/python.mjs', import.meta.url));
  const folder = await mkdtemp(join(tmpdir(), 'hivehub-'));
  /** With a pretend Python that ends with these numbers. Gives with what the script ends, and how often it asked for what went wrong. */
  const check = async (task, ...ends) => {
    await writeFile(join(folder, 'ends'), `${ends.join('\n')}\n`);
    await writeFile(join(folder, 'asked'), '');
    const env = { ...process.env, GITHUB_ACTIONS: 'true', PATH: `${folder}:${process.env.PATH}` };
    const { status } = spawnSync(process.execPath, [file, task], { env, encoding: 'utf8' });
    const asked = (await readFile(join(folder, 'asked'), 'utf8')).trim().split('\n');
    return [status, asked.length, asked.filter((words) => words.includes('--last-failed')).length];
  };
  const words = `#!/bin/sh\ncd '${folder}'\necho "$@" >> asked\nend=$(head -n 1 ends)\ntail -n +2 ends > rest\nmv rest ends\nexit $end\n`;
  await writeFile(join(folder, 'python'), words, { mode: 0o755 });
  assert.deepEqual(await check('test', 0), [0, 1, 0]);
  assert.deepEqual(await check('test', 1, 0), [0, 2, 1]);
  assert.deepEqual(await check('test', 1, 1), [1, 2, 1]); // that is really wrong
  assert.deepEqual(await check('test', 2), [2, 1, 0]); // and here it couldn't even start
  assert.deepEqual(await check('lint', 1), [1, 1, 0]);
  await rm(folder, { recursive: true });
});

test('nothing happens when nothing changed', () => {
  const same = {
    version: '0.05',
    commitSubject: 'Deploy v0.05',
    tagExistsRemotely: true,
    tagPointsToHead: true,
    workingTreeIsClean: true,
  };
  assert.ok(alreadyDeployedAndUnchanged(same));
  for (const change of [{ commitSubject: 'Fix' }, { tagExistsRemotely: false }, { tagPointsToHead: false }, { workingTreeIsClean: false }]) {
    assert.ok(!alreadyDeployedAndUnchanged({ ...same, ...change }));
  }
  assert.ok(pendingDeployVersion('Deploy v0.05', '0.05') && !pendingDeployVersion('Deploy v0.05', '0.06'));
});

test('return finds the right version', () => {
  const tags = ['v0.09', 'v0.100', 'v0.10', 'other', 'v0.99'];
  assert.deepEqual(sortedVersionTags(tags), ['v0.100', 'v0.99', 'v0.10', 'v0.09']);
  assert.equal(chooseTag('last', tags), 'v0.100');
  assert.equal(chooseTag('previous', tags), 'v0.99');
  assert.equal(chooseTag('0.10', tags), 'v0.10');
  assert.equal(chooseTag('hello', tags), null);
});

test('return keeps every file that the tests need of what stays the newest one', async () => {
  for (const name of NEWEST.filter((one) => one.endsWith('.mjs'))) {
    const code = await readFile(new URL(`../${name}`, import.meta.url), 'utf8');
    for (const [, file] of code.matchAll(/from '\.\/([^']+)'/g)) assert.ok(NEWEST.includes(`tests/${file}`), `${name} needs ${file}`);
    for (const [, folder] of code.matchAll(/from '\.\.\/([^/']+)\//g)) assert.ok(NEWEST.includes(folder), `${name} needs ${folder}`);
  }
});

test('deploy sees in the activity log that GitHub could not make it', () => {
  const entry = (source, result, commit) =>
    `### 28 Dec 2026, 15:00:00 · ${source} · ${result}\n\nTook 1m\n\n[run](https://x) · mode: push · commit ${commit} · by bartm6\n\n- \`15:00:00\` The check failed ([full list](details/a-1.txt))\n\n`;
  const log = [
    entry('app/publish', 'FAILED', 'abcdef1'),
    entry('app/publish', 'succeeded', 'abcdef2'),
    entry('Deploy (npm run deploy)', 'FAILED', 'abcdef3'),
  ].reduce((file, one) => withNewEntry(file, one, 'December 2026'), null);
  assert.equal(resultInLog(log, 'abcdef1999999').result, 'failed');
  assert.match(resultInLog(log, 'abcdef1999999').entry, /The check failed/);
  for (const other of ['abcdef2', 'abcdef3', '1234567']) assert.equal(resultInLog(log, other), null);
});

test('deploy finds the address that Cloudflare gave', () => {
  const said = (...targets) => `{"type":"wrangler-session","version":1}\n${JSON.stringify({ type: 'deploy', targets })}\n`;
  assert.equal(addressIn(said('https://hivehub.some-place.workers.dev', 'schedule: 23 4 * * *')), 'https://hivehub.some-place.workers.dev');
  for (const other of ['', said(), said('schedule: 1 * * * *'), said('http://hivehub.x.workers.dev', 'https://workers.dev.example.com'), '{"type":"deploy"}', '{"type":"command-failed"}']) {
    assert.equal(addressIn(other), null);
  }
});

test('deploy sees whether the Market works', async (t) => {
  const [asked, answers] = [[], []];
  t.mock.method(globalThis, 'fetch', async (address) => {
    asked.push(address);
    const [status, words] = answers.shift() ?? assert.fail('no internet');
    return new Response(words, { status });
  });
  const fine = [200, '{"version":1000000,"offers":[],"wanted":[],"online":[]}'];
  for (const [says, wrong, times] of [
    [[fine], null, 1],
    [[[500, '{"error":"something went wrong"}'], [200, '<html>'], fine], null, 3], // the new code isn't everywhere right away
    [Array(3).fill([500, '{"error":"something went wrong"}']), '500 {"error":"something went wrong"}', 3],
    [Array(3).fill([200, '{"hello":"This is HiveHub."}']), '200 {"hello":"This is HiveHub."}', 3],
    [[], 'no internet', 3],
  ]) {
    [asked.length, answers.length] = [0, 0];
    answers.push(...says);
    assert.equal(await wrongWithMarket('https://hivehub.test', { tries: 3, pause: 1 }), wrong);
    assert.deepEqual([asked.length, new Set(asked).size], [times, times]); // with the same address Cloudflare gives the same answer again
    for (const one of asked) assert.match(one, /^https:\/\/hivehub\.test\/market\?after=0&try=[\w-]{36}$/);
  }
});

test('version.json tells what the program needs to update', () => {
  assert.deepEqual(describe(Buffer.from('abc'), { version: '0.02', updatedAt: '2026-12-28T15:00:00.000Z', revision: 'x' }), {
    version: '0.02',
    updatedAt: '2026-12-28T15:00:00.000Z',
    size: 3,
    sha256: 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad',
  });
});

test('GitHub tells Cloudflare that there is a new version', async (t) => {
  const [asked, answers] = [[], []];
  t.mock.method(console, 'warn', () => {});
  t.mock.method(globalThis, 'fetch', async (address, { method, body }) => {
    asked.push(`${method} ${address} ${body}`);
    const [status, words] = answers.shift() ?? assert.fail('no internet');
    return new Response(words, { status });
  });
  const tell = () => tellCloudflare('https://hivehub.test', '0.40', { tries: 3, pause: 1 });
  const once = 'POST https://hivehub.test/newest {"version":"0.40"}';
  for (const [says, told, times] of [
    [[[200, '{}']], true, 1],
    [[[409, '{"error":"GitHub said 404"}'], [500, ''], [200, '{}']], true, 3], // the files weren't there yet
    [[[409, ''], [409, ''], [409, ''], [200, '{}']], false, 3],
    [[], false, 3], // and that never stops the publishing
  ]) {
    [asked.length, answers.length] = [0, 0];
    answers.push(...says);
    assert.equal(await tell(), told);
    assert.deepEqual(asked, Array(times).fill(once));
  }
});

test('the files that belong together agree', async () => {
  const read = (path) => readFile(new URL(`../${path}`, import.meta.url), 'utf8');
  const [workflow, update, publish, deploy, cloudflare, scripts, worker] = await Promise.all([
    read('.github/workflows/publish.yml'),
    read('hivehub/update.py'),
    read('scripts/release/publish.mjs'),
    read('scripts/release/deploy.mjs'),
    read('wrangler.jsonc'),
    read('package.json').then((text) => JSON.parse(text).scripts),
    read('worker/updates.js'),
  ]);
  for (const one of [update, worker]) assert.match(one, /https:\/\/github\.com\/bartm6\/HiveHub\/releases/);
  for (const file of ['HiveHub.zip', 'HiveHub.exe', 'version.json']) assert.ok(publish.includes(`'dist/${file}'`), file);
  assert.match(workflow, /^name: 'app\//m);
  const databases = [...cloudflare.matchAll(/"database_name": "([\w-]+)"/g)].map((found) => found[1]);
  assert.deepEqual(databases, ['hivehub-userdata']);
  for (const database of databases) assert.ok(deploy.includes(`'${database}'`), database); // it gets its tables with every deploy
  for (const command of ['dev', 'build', 'check', 'deploy', 'return']) assert.ok(scripts[command], command);
});
