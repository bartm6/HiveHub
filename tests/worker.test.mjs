/* The part of HiveHub that runs on Cloudflare: who you are, and what you collected. The Market has its own tests. */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { isNewer } from '../worker/updates.js';
import { DAY, ask, close, letter, logIn, now, once_a_day, open, packed, pair, place, releases, roblox } from './cloudflare.mjs';

const ROBLOX = place().ROBLOX;
const own = /KEY = (\{[^}]+\})/.exec(readFileSync(new URL('../worker/roblox.js', import.meta.url), 'utf8'))[1];
const HIVE = [{ Column: 1, Row: 1, Bee: 'Spicy', Level: 16, Beequip: 'Beret' }];
const found = (age, book = { Bee: 2 }) => ({ age, hive: HIVE, book, stack: { Bee: true } });

test('without the keys of Roblox it still knows the one from before', async () => {
  const kid = /kid: '([^']+)'/.exec(own)[1];
  for (const works of [null, false]) {
    roblox.works = works;
    const env = place();
    // only Roblox can sign with that one, so it gets as far as the signature
    assert.deepEqual(await ask(env, 'POST /login', { body: { token: await letter({}, { head: { kid } }) } }), [403, { error: 'signature' }]);
    assert.deepEqual(await ask(env, 'POST /login', { body: { token: await letter() } }), [500, { error: 'something went wrong' }]);
  }
  roblox.works = true;
});

test('logging in makes a person with a key of their own', async () => {
  const env = place();
  const first = await logIn(env);
  const [{ since, ...person }] = env.USERDATA.rows('people');
  assert.deepEqual(person, { id: 4815, username: 'zoe_bees', name: 'Zoë', collected: null, mine: null });
  assert.ok(Math.abs(since - now()) < 3);

  const second = await logIn(env, { name: 'Another name' }); // on another computer
  assert.notEqual(first, second);
  assert.equal(env.USERDATA.rows('people').length, 1);
  assert.deepEqual([env.USERDATA.rows('people')[0].name, env.USERDATA.rows('people')[0].since], ['Another name', since]);
  const logins = env.USERDATA.rows('logins');
  assert.equal(logins.length, 2);
  for (const key of [first, second]) assert.ok(!JSON.stringify(logins).includes(key), 'nobody can log in with what is in the table');
  for (const key of [first, second]) assert.deepEqual(await ask(env, 'GET /mine', { key }), [200, { collected: 0 }]);
});

test('nobody can say that they are somebody else', async () => {
  const env = place();
  const other = await pair();
  const good = await letter();
  const [head, , signature] = good.split('.');
  const forged = `${head}.${packed(JSON.stringify({ sub: '1', iss: ROBLOX, aud: '4006148853030684007', exp: now() + 600 }))}.${signature}`;
  for (const [token, why] of [
    [await letter({}, { by: other }), 'signature'],
    [forged, 'signature'],
    [`${head}..${signature}`, 'form'],
    [await letter({}, { head: { alg: 'none' } }), 'form'],
    [await letter({}, { head: { kid: 'another' } }), 'key'],
    [await letter({ iss: 'https://example.com/' }), 'sender'],
    [await letter({ aud: '123' }), 'not for HiveHub'],
    [await letter({ exp: now() - 5 }), 'too old'],
    [await letter({ exp: undefined }), 'too old'],
    [await letter({ sub: 'me' }), 'number'],
    ['hello', 'form'],
    [undefined, 'form'],
    [5, 'form'],
  ]) {
    assert.deepEqual(await ask(env, 'POST /login', { body: { token } }), [403, { error: why }]);
  }
  for (const raw of ['', 'null', '{', '[]', '"text"']) assert.equal((await ask(env, 'POST /login', { raw }))[0], 403);
  assert.deepEqual([env.USERDATA.rows('people'), env.USERDATA.rows('logins')], [[], []]);
  assert.equal(await logIn(env, { aud: ['123', '4006148853030684007'] }).then((key) => key.length), 64);
});

test('the names come from your page when they are not in the letter', async () => {
  const env = place();
  await logIn(env, { name: undefined, preferred_username: undefined });
  assert.deepEqual([env.USERDATA.rows('people')[0].username, env.USERDATA.rows('people')[0].name], ['zoe_bees', 'Zoë']);
});

test('what you collected is there on your other computer', async () => {
  const env = place();
  const [one, two] = [await logIn(env), await logIn(env)];
  const [status, { collected, ...rest }] = await ask(env, 'PUT /mine', { key: one, body: found(120) });
  assert.deepEqual([status, rest], [200, {}]);
  assert.ok(Math.abs(now() - 120 - collected) < 3);

  const mine = { hive: HIVE, book: { Bee: 2 }, stack: { Bee: true } };
  assert.deepEqual(await ask(env, 'GET /mine', { key: two }), [200, { collected, mine }]);
  assert.deepEqual(await ask(env, 'GET /mine?after=5', { key: two }), [200, { collected, mine }]);
  assert.deepEqual(await ask(env, `GET /mine?after=${collected}`, { key: two }), [200, { collected }]); // it has that already
});

test('the newest counts, also when another computer sends something old later', async () => {
  const env = place();
  const [one, two] = [await logIn(env), await logIn(env)];
  const [, { collected }] = await ask(env, 'PUT /mine', { key: one, body: found(60, { Bee: 3 }) });
  const [status, back] = await ask(env, 'PUT /mine', { key: two, body: found(5000, { Bee: 1 }) });
  assert.deepEqual([status, back.collected, back.mine.book], [200, collected, { Bee: 3 }]); // so it gets the newest
  const [, newer] = await ask(env, 'PUT /mine', { key: two, body: found(0, { Bee: 4 }) });
  assert.ok(newer.collected > collected && !('mine' in newer));
  assert.equal(JSON.parse(env.USERDATA.rows('people')[0].mine).book.Bee, 4);
  assert.ok((await ask(env, 'PUT /mine', { key: two, body: found(-99999) }))[1].collected <= now()); // never from the future
});

test('the same again is not written again', async () => {
  const env = place();
  const [one, two] = [await logIn(env), await logIn(env)];
  const written = () => env.USERDATA.sqlite.prepare('SELECT total_changes() AS many').get().many;
  const [spicy, rad] = [HIVE[0], { Column: 1, Row: 2, Bee: 'Rad', Combo: ['A', 'B'] }];
  const [, { collected }] = await ask(env, 'PUT /mine', { key: one, body: { ...found(600, { Bee: 2, Moai: 1 }), hive: [spicy, rad] } });
  const [many, people] = [written(), env.USERDATA.rows('people')];

  // the macro read it in another order, or it's your other computer
  const turned = { stack: { Bee: true }, book: { Moai: 1, Bee: 2 }, hive: [{ Bee: 'Rad', Combo: ['A', 'B'], Row: 2, Column: 1 }, spicy] };
  for (const [key, age] of [[one, 0], [two, 30], [one, 5000]]) {
    assert.deepEqual(await ask(env, 'PUT /mine', { key, body: { age, ...turned } }), [200, { collected }]);
  }
  assert.deepEqual([written(), env.USERDATA.rows('people')], [many, people]);
  assert.deepEqual(await ask(env, `GET /mine?after=${collected}`, { key: two }), [200, { collected }]);

  for (const other of [{ book: { Moai: 1, Bee: 3 } }, { book: null }, { hive: [spicy] }, { hive: [spicy, { ...rad, Combo: ['B', 'A'] }] }]) {
    const [, now_] = await ask(env, 'PUT /mine', { key: one, body: { age: 0, ...turned, ...other } }); // something in it is different
    assert.ok(now_.collected > collected && !('mine' in now_));
  }
  assert.equal(written(), many + 4);
  assert.deepEqual((await ask(env, 'PUT /mine', { key: two, body: { age: 300, ...turned } }))[1].mine.hive.length, 2); // that is older than what is there
});

test('the beequips that no bee wears', async () => {
  const env = place();
  const key = await logIn(env);
  const [scarf, beret] = [{ Beequip: 'Warm Scarf', Potential: '1/5' }, { Beequip: 'Beret' }];
  for (const [more, kept] of [
    [{ case: [scarf], storage: [beret, scarf] }, { case: [scarf], storage: [beret, scarf] }],
    [{ case: [], storage: null }, { case: [] }], // it couldn't look in the Beequip Storage
    [{}, {}], // an older app
  ]) {
    const [status, { collected }] = await ask(env, 'PUT /mine', { key, body: { ...found(0), ...more } });
    assert.equal(status, 200);
    const [, back] = await ask(env, 'GET /mine?after=0', { key });
    assert.deepEqual(back, { collected, mine: { hive: HIVE, book: { Bee: 2 }, stack: { Bee: true }, ...kept } });
  }
  for (const wrong of ['x', {}, [null], ['Beret'], Array(251).fill(beret)]) {
    for (const name of ['case', 'storage']) assert.equal((await ask(env, 'PUT /mine', { key, body: { ...found(0), [name]: wrong } }))[0], 400);
  }
});

test('what you wear, your badges and your stats', async () => {
  const env = place();
  const key = await logIn(env);
  const worn = {
    buffs: { 'Science Enhancement': 31 },
    items: [['Demon Mask', '+25% Pollen', '+35% Defense'], ['Petal Belt']],
    vouchers: [],
    badges: [['Quest', 4, 0.2526, '1,263']],
    stats: [['Convert Rate', '6938%']],
  };
  const none = { buffs: null, items: null, vouchers: null, badges: null, stats: null }; // it never looked at that
  for (const [more, kept] of [[worn, worn], [{ ...none, stats: worn.stats }, { stats: worn.stats }], [{}, {}]]) {
    const [status, { collected }] = await ask(env, 'PUT /mine', { key, body: { ...found(0), ...more } });
    assert.equal(status, 200);
    const [, back] = await ask(env, 'GET /mine?after=0', { key });
    assert.deepEqual(back, { collected, mine: { hive: HIVE, book: { Bee: 2 }, stack: { Bee: true }, ...kept } });
  }
  const long = (one) => [Array(251).fill([one]), [Array(41).fill(one)]];
  for (const name of ['items', 'vouchers', 'badges', 'stats']) {
    for (const wrong of ['x', 5, {}, ['Demon Mask'], [null], [{}], [['Demon Mask', null]], [['Demon Mask', ['x']]], ...long('x')]) {
      assert.equal((await ask(env, 'PUT /mine', { key, body: { ...found(0), [name]: wrong } }))[0], 400);
    }
  }
  for (const wrong of ['x', [], { a: null }, { a: {} }, Object.fromEntries(Array.from({ length: 41 }, (_, i) => [`buff ${i}`, i]))]) {
    assert.equal((await ask(env, 'PUT /mine', { key, body: { ...found(0), buffs: wrong } }))[0], 400);
  }
});

test('you only see and change your own things', async () => {
  const env = place();
  const [me, other] = [await logIn(env), await logIn(env, { sub: '99', name: 'B', preferred_username: 'b' })];
  await ask(env, 'PUT /mine', { key: me, body: found(0) });
  assert.deepEqual(await ask(env, 'GET /mine', { key: other }), [200, { collected: 0 }]);
  for (const key of [undefined, 'x', 'f'.repeat(64), `${me}0`, me.toUpperCase()]) {
    for (const [way, body] of [['GET /mine', undefined], ['PUT /mine', found(0)]]) {
      assert.deepEqual(await ask(env, way, { key, body }), [401, { error: 'log in again' }]);
    }
  }
});

test('only something that looks like a hive is kept', async () => {
  const env = place();
  const key = await logIn(env);
  const right = found(0);
  for (const body of [
    {}, [], { ...right, age: 'now' }, { ...right, age: undefined }, { ...right, hive: {} }, { ...right, hive: undefined }, { ...right, hive: ['bee'] },
    { ...right, hive: [null] }, { ...right, hive: [[]] }, { ...right, hive: Array(51).fill({}) }, { ...right, book: 5 }, { ...right, stack: [] }, { ...right, book: undefined },
  ]) {
    assert.deepEqual(await ask(env, 'PUT /mine', { key, body }), [400, { error: 'this is not a hive' }]);
  }
  for (const raw of ['', '{', 'null', JSON.stringify({ ...right, book: { a: 'x'.repeat(200_000) } })]) {
    assert.equal((await ask(env, 'PUT /mine', { key, raw }))[0], 400);
  }
  assert.equal(env.USERDATA.rows('people')[0].mine, null);
  await ask(env, 'PUT /mine', { key, body: { ...right, hive: [], book: null, stack: null, extra: 'something' } });
  assert.deepEqual(JSON.parse(env.USERDATA.rows('people')[0].mine), { hive: [], book: null, stack: null });
});

test('logging out, on this computer only', async () => {
  const env = place();
  const [one, two] = [await logIn(env), await logIn(env)];
  assert.deepEqual(await ask(env, 'POST /logout', { key: one }), [200, {}]);
  assert.deepEqual([(await ask(env, 'GET /mine', { key: one }))[0], (await ask(env, 'GET /mine', { key: two }))[0]], [401, 200]);
  assert.equal((await ask(env, 'POST /logout', { key: one }))[0], 200); // once more is fine
  assert.equal((await ask(env, 'POST /logout'))[0], 200);
});

test('a key works until it was not used for 90 days', async () => {
  const env = place();
  const key = await logIn(env);
  const used = (days) => env.USERDATA.sqlite.exec(`UPDATE logins SET used = ${now() - days * DAY}`);
  const ago = () => Math.round((now() - env.USERDATA.rows('logins')[0].used) / 3600);
  used(0.5);
  assert.equal((await ask(env, 'GET /mine', { key }))[0], 200);
  assert.equal(ago(), 12); // it isn't written down every time
  used(89);
  assert.equal((await ask(env, 'GET /mine', { key }))[0], 200);
  assert.equal(ago(), 0);
  used(91);
  assert.equal((await ask(env, 'GET /mine', { key }))[0], 401);
  await logIn(env);
  await once_a_day(env);
  assert.equal(env.USERDATA.rows('logins').length, 1);
  assert.equal(env.USERDATA.rows('people').length, 1);
});

test('who was not here for a year', async () => {
  const env = place();
  const BOB = { sub: '99', name: 'Bob', preferred_username: 'bob' };
  for (const key of [await logIn(env), await logIn(env, BOB)]) await ask(env, 'PUT /mine', { key, body: found(0) });
  env.USERDATA.sqlite.exec(`DELETE FROM logins WHERE person = 99`); // he logged out, or didn't use it for 90 days
  const has = async (days) => {
    env.USERDATA.sqlite.exec(`UPDATE people SET collected = ${now() - days * DAY}`);
    await once_a_day(env);
    return Object.fromEntries(env.USERDATA.rows('people').map(({ name, collected, mine }) => [name, [collected, mine].filter(Boolean).length]));
  };
  assert.deepEqual(await has(364), { Bob: 2, Zoë: 2 });
  assert.deepEqual(await has(366), { Bob: 0, Zoë: 2 }); // she is still there, she only didn't collect anything
  const key = await logIn(env, BOB);
  assert.deepEqual(await ask(env, 'GET /mine?after=5', { key }), [200, { collected: 0 }]); // then his app brings it again
  const [status, { collected }] = await ask(env, 'PUT /mine', { key, body: found(5) });
  assert.deepEqual([status, collected], [200, now() - 5]);
});

test('too often', async () => {
  const asked = [];
  const limiter = (success) => ({ limit: async ({ key }) => (asked.push(key), { success }) });
  const env = place({ MINE_RATE_LIMIT: limiter(true), LOGIN_RATE_LIMIT: limiter(true) });
  const key = await logIn(env);
  assert.equal((await ask(env, 'GET /mine', { key }))[0], 200);
  assert.deepEqual(asked, ['4815']);
  env.MINE_RATE_LIMIT = limiter(false);
  assert.deepEqual(await ask(env, 'GET /mine', { key }), [429, { error: 'too often' }]);
  env.MINE_RATE_LIMIT = { limit: async () => assert.fail('it has a problem itself') };
  assert.equal((await ask(env, 'GET /mine', { key }))[0], 200);
});

test('everybody hears at once that there is a new version', async () => {
  const env = place();
  const about = (version) => ({ version, updatedAt: '2026-12-31T15:00:00.000Z', size: 5, sha256: 'f'.repeat(64) });
  for (const version of ['0.39', '0.40', '0.41', '0.100']) releases[version] = about(version);
  const publish = (version) => ask(env, 'POST /newest', { body: { version } });
  const [zoe, bob] = [await logIn(env), await logIn(env, { sub: '99', name: 'Bob', preferred_username: 'bob' })];
  const [hers, his, old] = [await open(env, zoe, '0.39'), await open(env, bob, '0.39'), await open(env, bob)];
  const news = (line) => line.heard.flatMap(({ newest }) => newest ?? []);
  assert.deepEqual(await publish('0.40'), [200, { version: '0.40' }]);
  assert.deepEqual([news(hers), news(his), news(old)], [[about('0.40')], [about('0.40')], []]); // an old app can't take that

  for (const version of ['0.40', '0.39']) assert.equal((await publish(version))[0], 200); // it's said already, or it's older
  assert.deepEqual(await publish('0.99'), [409, { error: 'GitHub said 404' }]); // somebody made that up
  for (const wrong of ['', '1', 'x', '0.41/../v0.41', undefined, null, 5]) assert.deepEqual(await publish(wrong), [400, { error: 'this is not a version' }]);
  assert.equal((await ask(env, 'POST /newest'))[0], 400);
  assert.deepEqual([news(hers).length, news(his).length], [1, 1]);

  await close(env, his);
  await publish('0.41');
  assert.deepEqual([news(hers).at(-1), news(his).length], [about('0.41'), 1]);
  for (const [version, hears] of [['0.40', [about('0.41')]], ['0.41', []], ['0.42', []], ['x', []], [undefined, []]]) {
    const line = await open(env, bob, version); // who wasn't there hears it when HiveHub opens
    assert.deepEqual(news(line), hears, version);
    await close(env, line);
  }
  await publish('0.100');
  assert.equal(news(hers).at(-1).version, '0.100');
  assert.deepEqual([isNewer('0.100', '0.99'), isNewer('1.00', '0.100'), isNewer('0.99', '0.100'), isNewer('0.99', '1.00'), isNewer('0.40', '0.40')], [true, true, false, false, false]);
});

test('everything else', async () => {
  const env = place();
  assert.deepEqual(await ask(env, 'GET /'), [200, { hello: 'This is HiveHub.' }]);
  for (const way of ['GET /login', 'POST /mine', 'DELETE /mine', 'GET /mine/', 'GET /people', 'GET /toString']) {
    assert.deepEqual(await ask(env, way), [404, { error: 'there is nothing here' }]);
  }
});

test('when Roblox or the database has a problem', async (t) => {
  t.mock.method(console, 'error', () => {});
  const env = place();
  t.mock.timers.enable({ apis: ['Date'], now: Date.now() + 2 * 3600 * 1000 }); // the keys of Roblox are old by now
  roblox.works = false;
  assert.equal((await ask(env, 'POST /login', { body: { token: await letter() } }))[0], 200); // but it still knows them
  assert.deepEqual(await ask(env, 'POST /login', { body: { token: await letter({}, { head: { kid: 'new' } }) } }), [500, { error: 'something went wrong' }]);
  roblox.works = true;
  roblox.keys.push({ ...roblox.keys[0], kid: 'new' });
  assert.equal((await ask(env, 'POST /login', { body: { token: await letter({}, { head: { kid: 'new' } }) } }))[0], 200);
  const count = roblox.asked.length;
  for (let i = 0; i < 5; i++) assert.equal((await ask(env, 'POST /login', { body: { token: await letter({}, { head: { kid: `made up ${i}` } }) } }))[0], 403);
  assert.equal(roblox.asked.length, count); // somebody who makes up names doesn't make it ask Roblox every time
  env.USERDATA = { prepare: () => assert.fail('no database') };
  assert.equal((await ask(env, 'GET /mine', { key: 'f'.repeat(64) }))[0], 500);
  env.market.sqlite.exec('INSERT INTO unlisted (person, thing, until) VALUES (1, 2, 3)');
  await once_a_day(env);
  assert.deepEqual(env.market.rows('unlisted'), []); // the Market doesn't need that one
});

test('the settings belong to the code', () => {
  const settings = JSON.parse(readFileSync(new URL('../wrangler.jsonc', import.meta.url), 'utf8').replace(/^\s*\/\/.*$/gm, ''));
  assert.deepEqual(settings.d1_databases.map((one) => [one.binding, one.database_name]), [['USERDATA', 'hivehub-userdata']]);
  assert.deepEqual(settings.ratelimits.map((one) => one.name), ['LOGIN_RATE_LIMIT', 'MINE_RATE_LIMIT', 'MARKET_RATE_LIMIT']);
  assert.deepEqual(settings.durable_objects.bindings, [{ name: 'SWITCHBOARD', class_name: 'Switchboard' }]);
  assert.deepEqual(settings.migrations[0], { tag: 'v1', new_sqlite_classes: ['Switchboard'] }); // Cloudflare took this one already
  assert.ok(settings.name === 'hivehub' && settings.workers_dev && settings.main === 'worker/index.js' && settings.cache.enabled);
  const client = (file) => /CLIENT = ['"](\d+)['"]/.exec(readFileSync(new URL(`../${file}`, import.meta.url), 'utf8'))[1];
  assert.equal(client('worker/roblox.js'), client('hivehub/roblox.py'));
});
