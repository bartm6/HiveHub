/* A pretend Cloudflare and a pretend Roblox for the tests: real SQLite databases in the memory in place of the ones there. */
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import worker, { Switchboard } from '../worker/index.js';

export const ROBLOX = 'https://apis.roblox.com/oauth/';
export const DAY = 24 * 3600;
export const now = () => Math.floor(Date.now() / 1000);
let clock = Date.now(); // this one stands still, until a test says how much later it is. So it doesn't matter how fast a computer is
Date.now = () => clock;

const rowsOf = (sqlite, table) => sqlite.prepare(`SELECT * FROM ${table}`).all().map((row) => ({ ...row }));

class Statement {
  constructor(db, words, statement, values = []) {
    Object.assign(this, { db, words, statement, values });
  }
  bind(...values) {
    return new Statement(this.db, this.words, this.statement, values);
  }
  async all() {
    return (await this.db.batch([this]))[0];
  }
  async run() {
    return this.all();
  }
  async first() {
    return (await this.all()).results[0] ?? null;
  }
}
class Database {
  sqlite = new DatabaseSync(':memory:');
  asked = []; // every trip to it, with what was asked in that one
  travel = async (words, back) => {}; // that takes no time at all here
  constructor(name) {
    const tables = new URL(`../migrations/${name}/`, import.meta.url);
    this.sqlite.exec('PRAGMA foreign_keys = ON');
    for (const file of readdirSync(tables).sort()) this.sqlite.exec(readFileSync(new URL(file, tables), 'utf8'));
  }
  prepare(words) {
    return new Statement(this, words, this.sqlite.prepare(words));
  }
  does({ statement, values }) {
    const count = () => this.sqlite.prepare('SELECT total_changes() AS changes, last_insert_rowid() AS last_row_id').get();
    const before = count();
    const results = statement.all(...values).map((row) => ({ ...row }));
    const { changes, last_row_id } = count();
    return { results, meta: { changes: changes - before.changes, last_row_id } };
  }
  /** All of them, or none when one of them doesn't work. */
  async batch(statements) {
    const all = statements.map(({ words }) => words);
    this.asked.push(all);
    await this.travel(all, false);
    try {
      this.sqlite.exec('BEGIN');
      const results = statements.map((one) => this.does(one));
      this.sqlite.exec('COMMIT');
      return results;
    } catch (problem) {
      this.sqlite.exec('ROLLBACK');
      throw problem;
    } finally {
      await this.travel(all, true);
    }
  }
  rows(table) {
    return rowsOf(this.sqlite, table);
  }
}

/** The database inside the switchboard. It doesn't have to travel, so it answers at once. Like the real one it only takes as many values as
 * there are places for, and it says nothing about how many rows changed. */
class Inside {
  sqlite = new DatabaseSync(':memory:');
  asked = []; // everything that was asked
  exec(words, ...values) {
    const places = Math.max(0, ...Array.from(words.matchAll(/\?(\d+)/g), ([, number]) => Number(number)));
    assert.equal(values.length, places, `values for ${words}`);
    assert.ok(values.every((one) => one === null || ['number', 'string'].includes(typeof one)), `${values}`);
    this.asked.push(words);
    const several = /;\s*\S/.test(words); // only for the tables. After the last one there can't be anything else
    assert.ok(!several || words.endsWith(';'), 'there is still something behind it');
    const rows = several ? this.sqlite.exec(words) : this.sqlite.prepare(words).all(...values);
    return { toArray: () => (rows ?? []).map((row) => ({ ...row })) };
  }
  rows(table) {
    return rowsOf(this.sqlite, table);
  }
}

export const pair = () => crypto.subtle.generateKey({ name: 'ECDSA', namedCurve: 'P-256' }, true, ['sign', 'verify']);
const real = await pair();
export const roblox = { keys: [{ ...(await crypto.subtle.exportKey('jwk', real.publicKey)), kid: 'the-key', alg: 'ES256', use: 'sig' }], works: true, asked: [] };
export const releases = {}; // what GitHub has: for every version its version.json
globalThis.fetch = async (address) => {
  const release = /^https:\/\/github\.com\/bartm6\/HiveHub\/releases\/download\/v([\d.]+)\/version\.json$/.exec(address);
  if (release) return releases[release[1]] ? Response.json(releases[release[1]]) : new Response('Not Found', { status: 404 });
  roblox.asked.push(String(address));
  if (roblox.works === null) throw new TypeError('no internet');
  if (!roblox.works) return new Response('Not now', { status: 503 });
  if (address === `${ROBLOX}v1/certs`) return Response.json({ keys: roblox.keys });
  if (address === 'https://users.roblox.com/v1/users/4815') return Response.json({ id: 4815, name: 'zoe_bees', displayName: 'Zoë' });
  return new Response('', { status: 404 });
};

export const packed = (raw) => Buffer.from(raw).toString('base64url');
/** What Roblox says about somebody, with its signature under it. */
export async function letter(different = {}, { by = real, head = {} } = {}) {
  const said = { sub: '4815', name: 'Zoë', preferred_username: 'zoe_bees', iss: ROBLOX, aud: '4006148853030684007', iat: now(), exp: now() + 600, ...different };
  const words = [{ alg: 'ES256', kid: 'the-key', typ: 'JWT', ...head }, said].map((one) => packed(JSON.stringify(one))).join('.');
  return `${words}.${packed(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, by.privateKey, Buffer.from(words)))}`;
}

/** One end of a line. What this end says, comes out at the other. */
class Line {
  readyState = 1;
  heard = [];
  send(words) {
    if (this.readyState !== 1) throw new TypeError("Can't call WebSocket send() after close().");
    this.other.heard.push(JSON.parse(words));
  }
  close() {
    this.readyState = this.other.readyState = 3;
  }
  serializeAttachment(what) {
    this.attached = what;
  }
  deserializeAttachment() {
    return this.attached;
  }
}
globalThis.WebSocketPair = class {
  constructor() {
    [this[0], this[1]] = [new Line(), new Line()];
    [this[0].other, this[1].other] = [this[1], this[0]];
  }
};
globalThis.WebSocketRequestResponsePair = class {};
const Answer = globalThis.Response;
globalThis.Response = class extends Answer {
  constructor(body, more) {
    super(body, more?.status === 101 ? {} : more); // only Cloudflare can make one with a line in it
    if (more?.status === 101) Object.assign(this, { webSocket: more.webSocket });
  }
};
/** What the switchboard has at Cloudflare: its lines, its database, what it wrote down, and when its alarm goes. */
export class Lines {
  all = [];
  written = new Map();
  alarm = null;
  storage = {
    sql: new Inside(),
    /** All of it, or nothing when something in it doesn't work. */
    transactionSync: (what) => {
      const { sqlite } = this.storage.sql;
      sqlite.exec('SAVEPOINT before');
      try {
        const found = what();
        assert.ok(!(found instanceof Promise), 'this can not wait for anything');
        return found;
      } catch (problem) {
        sqlite.exec('ROLLBACK TO before');
        throw problem;
      } finally {
        sqlite.exec('RELEASE before');
      }
    },
    get: async (name) => this.written.get(name),
    put: async (name, what) => void this.written.set(name, structuredClone(what)),
    setAlarm: async (at) => void (this.alarm = at),
    getAlarm: async () => this.alarm,
  };
  setWebSocketAutoResponse() {}
  acceptWebSocket(line, tags) {
    this.all.push(Object.assign(line, { tags }));
  }
  getWebSockets(tag) {
    return this.all.filter((line) => !tag || line.tags.includes(tag));
  }
  getTags(line) {
    return line.tags;
  }
  getWebSocketAutoResponseTimestamp(line) {
    return line.pinged ?? null;
  }
}

/** Everything that the Worker has there. For the tests there is also `board`, the switchboard itself, and `market`: its database. */
export function place(more = {}) {
  const env = { USERDATA: new Database('userdata'), ...more };
  const lines = new Lines();
  const board = new Switchboard(lines, env);
  const fetch = async (request) => {
    env.trips.push(new URL(request.url).pathname);
    await env.travel();
    const answer = await board.fetch(request);
    await env.travel();
    return answer;
  };
  env.SWITCHBOARD = { idFromName: (name) => name, get: (name) => (assert.equal(name, 'everybody'), { fetch }) };
  return Object.assign(env, { board, market: lines.storage.sql, trips: [], travel: async () => {} }); // that takes no time at all here
}
/** So many seconds from now. In the meantime every app says ping, and the alarm goes when it has to. */
export async function later(env, seconds) {
  const { state } = env.board;
  for (const end = Date.now() + seconds * 1000; ; ) {
    const next = Math.min(state.alarm ?? Infinity, end);
    clock = Math.max(clock, next);
    for (const line of state.all) line.pinged = new Date(Date.now());
    if (next === end) return;
    state.alarm = null;
    await env.board.alarm();
  }
}
/** This computer goes to sleep, so it doesn't say ping for so many seconds. The others do. */
export async function sleep(env, line, seconds = 151) {
  const before = line.other.pinged;
  await later(env, seconds);
  line.other.pinged = before;
}
/** Opens HiveHub on a computer. Gives the end of the line that is there. Old versions don't say which one they are. `market` is the
 * version of the Market that it has, when that is open already. */
export async function open(env, key, version, market) {
  const address = `https://hivehub.test/line?${new URLSearchParams({ ...(version && { version }), ...(market !== undefined && { market }) })}`;
  const answer = await worker.fetch(new Request(address, { headers: { Authorization: `Bearer ${key}`, Upgrade: 'websocket' } }), env);
  return answer.webSocket ?? answer.status;
}
/** Somebody opens the Market in HiveHub, where it has this version of it. Or closes it, with null. */
export const looks = (env, line, market) => env.board.webSocketMessage(line.other, JSON.stringify({ market }));
/** Closes HiveHub again. */
export async function close(env, line) {
  line.close();
  await env.board.webSocketClose(line.other);
}
export async function ask(env, way, { key, body, raw } = {}) {
  const [method, path] = way.split(' ');
  const text = raw ?? (body === undefined ? undefined : JSON.stringify(body));
  const headers = { ...(key && { Authorization: `Bearer ${key}` }), ...(text !== undefined && { 'Content-Length': String(Buffer.byteLength(text)) }) };
  const answer = await worker.fetch(new Request(`https://hivehub.test${path}`, { method, headers, body: text }), env);
  // Cloudflare may only keep what is the same for everybody
  const keeps = method === 'GET' && !key && answer.status === 200 ? { '/market': 10, '/prices': 60 }[path.split('?')[0]] : 0;
  assert.equal(answer.headers.get('Cache-Control'), keeps ? `public, max-age=${keeps}` : 'no-store');
  return [answer.status, await answer.json()];
}
export async function logIn(env, different) {
  const [status, { key }] = await ask(env, 'POST /login', { body: { token: await letter(different) } });
  assert.equal(status, 200);
  assert.match(key, /^[0-9a-f]{64}$/);
  return key;
}
export const once_a_day = (env) => worker.scheduled({}, env);
