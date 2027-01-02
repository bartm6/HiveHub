/* One line for everything: an app only gets what it doesn't have yet, and the databases aren't asked more than that takes. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { DAY, ask, close, later, logIn, looks, now, once_a_day, open, place, sleep } from './cloudflare.mjs';
import { BOB, EVE, MINE, ONE, SCARF, heard, last, market } from './people.mjs';

const MINUTE = 60;
const MARKET = (line) => line.heard.flatMap(({ market }) => market ?? []);
const ofAll = async (env) => (await ask(env, 'GET /market'))[1];
/** Opens HiveHub, and then the Market. */
const opens = async (env, key) => {
  const line = await open(env, key, '0.40');
  await looks(env, line, (await ofAll(env)).version);
  return line;
};
const without_age = ({ age, fixed, online, ...one }) => one;

/** What an app does with it: it puts what is new on top of what it has. */
class App {
  constructor({ version, offers, wanted, online }) {
    this.version = version;
    this.offers = new Map([...offers, ...wanted].map((one) => [one.id, without_age(one)]));
    this.online = new Set(online);
  }
  take({ version, offers = [], wanted = [], gone = [], came = [], left = [], online }) {
    this.version = version;
    if (online) this.online = new Set(online); // what it says about a new listing can be a bit newer than this
    for (const id of gone) this.offers.delete(id);
    for (const one of [...offers, ...wanted]) {
      this.offers.set(one.id, without_age(one));
      if (one.online !== undefined) this.online[one.online ? 'add' : 'delete'](one.seller);
    }
    for (const person of came) this.online.add(person);
    for (const person of left) this.online.delete(person);
  }
  /** The same for everybody: all listings, and which sellers are there. */
  get all() {
    const offers = [...this.offers.values()].sort((one, other) => other.id - one.id);
    return { offers, online: [...new Set(offers.map(({ seller }) => seller))].filter((person) => this.online.has(person)).sort() };
  }
}

/** Always the same row of numbers below `most`, so that a mistake can be found again. */
function dice(seed) {
  let state = seed;
  return (most) => {
    state = (state * 48271) % 2147483647;
    return state % most;
  };
}

for (const seed of [174, 322, 470]) {
  test(`whatever happens, an app has the same as the Market (${seed})`, async () => {
    const roll = dice(seed);
    const pick = (list) => list[roll(list.length)];
    const { env, zoe, bob, eve } = await market();
    const dan = await open(env, await logIn(env, { sub: '55', name: 'Dan', preferred_username: 'dan' })); // he only looks
    let sees = false;
    const everything = { book: { Moai: 9, 'Red X': 9, Saturn: 9, 'Leo Star Sign': 60 }, stack: null, age: 0 };
    for (const key of [zoe, bob, eve]) await ask(env, 'PUT /mine', { key, body: { ...everything, hive: [SCARF] } });
    const start = await ofAll(env);
    const [asks, listens] = [new App(start), new App(start)];
    const lines = new Map();
    const people = { [zoe]: {}, [bob]: BOB, [eve]: EVE };
    const post = (way) => async (key, body) => ask(env, way, { key, body });
    const [sell, say] = [post('POST /market'), post('POST /trades')];
    const open_trades = () => env.market.rows('trades').filter(({ state }) => ['asked', 'yes', 'meeting'].includes(state));
    const keyOf = (number) => ({ 4815: zoe, 99: bob, 66: eve })[number];
    const someone = () => pick([zoe, bob, eve]);
    const price = () => ({ amount: 1 + roll(2), signs: 1 + roll(9), wants: [] });
    const actions = {
      sells: () => sell(someone(), { item: pick(['Moai', 'Red X', 'Saturn']), ...price() }),
      wants: () => sell(someone(), { item: pick(['Tabby Cub Skin', 'Cub Buddy Voucher']), buying: true, ...price() }),
      changes: async () => {
        const one = pick(env.market.rows('offers'));
        for (const seconds of one ? [0, 5 * MINUTE + 7] : []) {
          await later(env, seconds); // most of the time it's too soon at first
          await sell(keyOf(one.seller), { item: one.item, buying: Boolean(one.buying), instead: one.id, ...price(), amount: one.amount });
        }
      },
      unlists: () => ask(env, `DELETE /market?id=${pick(env.market.rows('offers'))?.id ?? 1}`, { key: someone() }),
      again: async () => {
        const one = pick(env.market.rows('offers').filter(({ shows }) => shows === null));
        if (one) await sell(keyOf(one.seller), { again: one.id });
      },
      buys: async () => {
        const one = pick((await ofAll(env)).offers);
        if (one) await say(someone(), { offer: one.id, amount: one.amount, signs: one.signs, wants: one.wants });
      },
      answers: async () => {
        const one = pick(open_trades());
        if (!one) return;
        for (const number of [one.seller, one.buyer]) await say(keyOf(number), { trade: one.id, say: { asked: pick(['yes', 'yes', 'no']), yes: 'join', meeting: pick(['done', 'done', 'stop']) }[one.state], server: ONE });
      },
      comes_or_goes: async () => {
        const key = someone();
        if (!lines.has(key)) lines.set(key, await open(env, key, '0.40'));
        else {
          await close(env, lines.get(key));
          lines.delete(key);
        }
      },
      is_away: () => say(someone(), { say: pick(['away', 'back']) }),
      collects: () => ask(env, 'PUT /mine', { key: someone(), body: { ...everything, book: { ...everything.book, Moai: roll(9), Saturn: roll(4) }, hive: pick([[SCARF], []]) } }),
      has_another_name: async () => {
        const key = pick([bob, eve]);
        await logIn(env, { ...people[key], name: pick(['Bobby', 'Eva', people[key].name]) });
      },
      looks: () => looks(env, dan, (sees = !sees) ? listens.version : null),
      waits: () => later(env, pick([1, 3, 6, 16, 60, 24 * 60]) * MINUTE + 7), // never right in the second that something comes back
      next_day: () => once_a_day(env),
    };
    const states = new Set();
    for (let i = 0; i < 160; i++) {
      const what = pick([...Object.keys(actions), 'sells', 'buys', 'answers', 'answers']);
      const before = MARKET(dan).length;
      await actions[what]();
      for (const { state } of env.market.rows('trades')) states.add(state);
      assert.ok(sees || MARKET(dan).length === before, `${i} ${what}: he doesn't hear what he can't see`);
      for (const news of MARKET(dan).slice(before)) {
        assert.equal(news.from, listens.version, `${i} ${what}: nothing was skipped`);
        listens.take(news);
      }
      const [, news] = await ask(env, `GET /market?after=${asks.version}`);
      assert.ok(news.version === asks.version || news.gone, `${i} ${what}: only what changed`);
      asks.take(news);
      const all = new App(await ofAll(env));
      assert.deepEqual(asks.all, all.all, `${i} ${what}: for who asks it`);
      if (sees) assert.deepEqual(listens.all, all.all, `${i} ${what}: for who hears it`);
      assert.equal(asks.version, all.version, `${i} ${what}`);
    }
    assert.ok(states.size > 3); // a lot of things really happened
  });
}

for (const seed of [5, 91]) {
  test(`a lot happens at the same moment (${seed})`, async () => {
    const roll = dice(seed);
    const pick = (list) => list[roll(list.length)];
    const { env, zoe, bob, eve, sell, say } = await market();
    // Everything is far away, and one trip takes a lot longer than the other.
    env.travel = env.USERDATA.travel = async () => {
      for (let i = pick([0, 0, 1, 2, 80]); i; i--) await new Promise((ready) => void setImmediate(ready));
    };
    const start = async (key) => ({ key, line: await open(env, key, '0.40'), sees: false, app: new App(await ofAll(env)), read: 0 });
    const [his, hers] = [await start(bob), await start(eve)];
    let zoes = await open(env, zoe, '0.40');
    const listen = (one) => {
      const all = MARKET(one.line);
      for (const news of all.slice(one.read)) {
        assert.ok(news.from <= one.app.version, 'nothing was skipped');
        one.app.take(news);
      }
      one.read = all.length;
    };
    const looks_or_not = async (one) => looks(env, one.line, (one.sees = !one.sees) ? one.app.version : null);
    const has_another = async (one) => {
      await close(env, one.line);
      listen(one);
      Object.assign(one, { line: await open(env, one.key, '0.40', one.sees ? one.app.version : undefined), read: 0 });
    };
    const actions = [
      () => sell({ item: pick(['Moai', 'Red X']), signs: 1 + roll(9) }),
      () => sell({ item: pick(['Moai', 'Red X']), signs: 1 + roll(9) }),
      () => ask(env, `DELETE /market?id=${pick(env.market.rows('offers'))?.id}`, { key: zoe }),
      () => say(zoe, { say: pick(['away', 'back']) }),
      async () => {
        await close(env, zoes);
        zoes = await open(env, zoe, '0.40');
      },
    ];
    for (let i = 0; i < 60; i++) {
      const theirs = [his, hers].map((one) => pick([looks_or_not, looks_or_not, has_another, has_another, async () => {}])(one));
      await Promise.all([...theirs, ...[0, 0, 0].map(() => pick(actions)())]);
      const all = new App(await ofAll(env));
      for (const one of [his, hers]) {
        listen(one);
        if (one.sees) assert.deepEqual(one.app.all, all.all, String(i));
      }
    }
  });
}

test('something old never comes after something new', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell } = await market();
  const first = await ofAll(env);
  const lines = { eve: await opens(env, eve), bob: await open(env, bob, '0.40') };
  const takes_out = (id) => () => ask(env, `DELETE /market?id=${id}`, { key: zoe });
  for (const [one, newer] of [
    [() => looks(env, lines.bob, first.version), () => sell({ item: 'Moai', signs: 8 })],
    [async () => (lines.another = await open(env, bob, '0.40', first.version)), takes_out(scarf)],
    [() => looks(env, lines.another, first.version), () => looks(env, lines.another, null)],
  ]) {
    // Whether somebody asks it too often takes so long, that there is something newer before that is known.
    const [on_its_way, there] = [Promise.withResolvers(), Promise.withResolvers()];
    let times = 0; // the first one of these is for the key, when it's a new line
    const limit = async () => {
      if (times++ === (one.toString().includes('open(') ? 1 : 0)) {
        on_its_way.resolve();
        await there.promise;
      }
      return { success: true };
    };
    env.MINE_RATE_LIMIT = { limit };
    const all = [one()];
    await on_its_way.promise;
    all.push(newer());
    await new Promise((done) => void setTimeout(done, 20));
    there.resolve();
    await Promise.all(all);
  }
  const { another } = lines;
  delete lines.another;
  assert.equal(MARKET(another).length, 2);
  await takes_out(moai)();
  assert.equal(MARKET(another).length, 2); // the Market is closed there, so he doesn't hear this
  const all = new App(await ofAll(env));
  for (const [name, line] of Object.entries(lines)) {
    const app = new App(first);
    for (const news of MARKET(line)) app.take(news);
    assert.deepEqual([app.version, app.all], [all.version, all.all], name);
  }
});

test('who has the Market only gets what is different', async () => {
  const { env, zoe, bob, moai, scarf, sell } = await market();
  await later(env, 5 * MINUTE); // before that she can't change a price
  const his = await opens(env, bob);
  const { version } = await ofAll(env);
  assert.deepEqual((await ask(env, `GET /market?after=${version}`))[1], { version, online: [] });
  const red = await sell({ item: 'Red X', signs: 8 });
  await sell({ item: 'Moai', signs: 7, instead: moai });
  await ask(env, `DELETE /market?id=${scarf}`, { key: zoe });
  const [, news] = await ask(env, `GET /market?after=${version}`);
  assert.deepEqual([news.offers.map(({ id, signs }) => [id, signs]), news.wanted, news.gone], [[[red, 8], [moai, 7]], [], [scarf]]);
  assert.deepEqual(MARKET(his).slice(1).map(({ offers, gone }) => [offers.map(({ id }) => id), gone]), [[[red], []], [[moai], []], [[], [scarf]]]);

  // That works for a while. After that, or for who has a version that nobody knows, it's everything.
  const everything = await ofAll(env);
  for (const after of [0, 1, -5, 1e9, 'x', version - 500]) assert.deepEqual((await ask(env, `GET /market?after=${after}`))[1], everything, String(after));
  const insert = env.market.sqlite.prepare('INSERT INTO changed (offer) VALUES (?)');
  for (let i = 0; i < 1200; i++) insert.run(red);
  await once_a_day(env);
  const newest = (await ofAll(env)).version;
  assert.equal(env.market.rows('changed').length, 1000);
  assert.deepEqual((await ask(env, `GET /market?after=${newest - 1000}`))[1].offers.map(({ id }) => id), [red]);
  assert.deepEqual((await ask(env, `GET /market?after=${newest - 1001}`))[1], await ofAll(env));

  // An app before 0.38 says it in another way, and that one doesn't know what to do with only a part of it.
  assert.deepEqual((await ask(env, `GET /market?version=${newest}`))[1], { version: newest, online: [] });
  const whole = (await ask(env, `GET /market?version=${newest - 1}`))[1];
  assert.deepEqual([whole.offers.map(({ id }) => id), 'gone' in whole], [[red, moai], false]);
});

test('what a new line hears', async () => {
  const env = place();
  const zoe = await logIn(env);
  const all = async (key) => (await open(env, key, '0.40')).heard;
  assert.deepEqual(await all(zoe), [{ trades: [], you: { offers: [] }, done: 0, collected: 0 }]);
  await ask(env, 'PUT /mine', { key: zoe, body: MINE });
  const { collected } = env.USERDATA.rows('people')[0];
  assert.deepEqual(await all(zoe), [{ trades: [], you: { offers: [] }, done: 0, collected }]);
});

test('your own listings are always there, also when the Market is closed', async () => {
  const { env, zoe, bob, moai, scarf, sell, buy, meet, does } = await market();
  const [hers, his] = [await open(env, zoe, '0.40'), await open(env, bob, '0.40')];
  const { you } = heard(hers)[0];
  assert.deepEqual(you.offers.map(({ id, age, fixed, ...one }) => [id, age < 3, fixed > 297, one]), [
    [scarf, true, true, { item: 'Warm Scarf', about: { Potential: '1/5', Modifiers: ['+26% Energy'], Waxes: 0, WaxKinds: [] }, amount: 1, signs: 5, wants: [['Kazoo', 1, { Potential: '4/5' }], ['Kazoo', 1]], buying: 0, seller: 4815, name: 'Zoë', username: 'zoe_bees', rep: 0 }],
    [moai, true, true, { item: 'Moai', about: null, amount: 1, signs: 5, wants: [], buying: 0, seller: 4815, name: 'Zoë', username: 'zoe_bees', rep: 0 }],
  ]); // prettier-ignore
  const offers = () => heard(hers).at(-1).you.offers.map(({ id, signs }) => [id, signs]);
  const red = await sell({ item: 'Red X', signs: 8 });
  assert.deepEqual(offers(), [[red, 8], [scarf, 5], [moai, 5]]);
  await later(env, 5 * MINUTE);
  await sell({ item: 'Moai', signs: 7, instead: moai });
  assert.deepEqual(offers(), [[red, 8], [scarf, 5], [moai, 7]]);
  await ask(env, `DELETE /market?id=${scarf}`, { key: zoe });
  assert.deepEqual(offers(), [[red, 8], [moai, 7]]);
  await does(zoe, (await buy(bob, moai))[1].id, 'no');
  assert.deepEqual([offers(), heard(hers).at(-1).you.out.map(({ id }) => id)], [[[red, 8]], [moai]]);
  await later(env, heard(hers).at(-1).you.out[0].left);
  const { you: now_ } = heard(await open(env, zoe, '0.40'))[0];
  assert.deepEqual([now_.offers.map(({ id }) => id), now_.out], [(await ofAll(env)).offers.map(({ id }) => id), []]); // in that very second
  await later(env, MINUTE);
  assert.deepEqual([offers(), heard(hers).at(-1).you.out], [[[red, 8], [moai, 7]], []]);
  const { id } = (await buy(bob, red))[1];
  await meet(bob, id);
  for (const key of [bob, zoe]) await does(key, id, 'done');
  assert.deepEqual(offers(), [[moai, 7]]);
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: {} } });
  assert.deepEqual(offers(), []);
  assert.deepEqual([MARKET(hers), MARKET(his)], [[], []]); // and that is all that they heard
  const asked = env.market.asked.flat().filter((words) => /FROM changed WHERE version/.test(words));
  assert.deepEqual(asked, []); // nobody had to know what was different
});

test('who opens the Market gets what they missed, and then every change until they close it', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell } = await market();
  const before = new App(await ofAll(env));
  const [his, eves] = [await open(env, bob, '0.40'), await opens(env, eve)];
  const red = await sell({ item: 'Red X', signs: 8 });
  assert.deepEqual([MARKET(his).length, MARKET(eves).length], [0, 2]);
  await looks(env, his, before.version);
  const [missed] = MARKET(his);
  assert.deepEqual([missed.from, missed.version, missed.offers.map(({ id }) => id)], [before.version, before.version + 1, [red]]);
  assert.deepEqual([missed.gone, missed.online], [[], []]);
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  await looks(env, his, null);
  await ask(env, `DELETE /market?id=${scarf}`, { key: zoe });
  assert.deepEqual([MARKET(his).length, MARKET(his).at(-1).gone, MARKET(eves).length], [2, [moai], 4]);
  for (const news of MARKET(his)) before.take(news);
  assert.ok(before.offers.has(scarf)); // that is old now, but nobody sees it
  await looks(env, his, before.version);
  before.take(MARKET(his).at(-1));
  assert.deepEqual(before.all, new App(await ofAll(env)).all);

  // Nothing is different, or it's too long ago, or there was nothing yet. And it can be closed before the answer is there.
  const { version } = before;
  for (const has of [version, 5, 0, 'x', 1e9, -5]) {
    const [so_far, hears] = [MARKET(his).length, has === version ? { from: version, version } : { version }];
    await looks(env, his, has);
    assert.deepEqual(MARKET(his).slice(so_far), [{ ...hears, online: [] }], String(has));
  }
  await Promise.all([looks(env, his, version), looks(env, his, null)]);
  const problem = console.error;
  console.error = () => {};
  const hears = his.heard.length;
  env.market.exec = () => (delete env.market.exec, assert.fail('there is a problem')); // only with the first one
  await Promise.all([looks(env, his, version), looks(env, his, version), looks(env, his, null)]);
  assert.equal(his.heard.length, hears + 1);
  const so_far = his.heard.length;
  for (const odd of ['', 'hello', '5', 'null', '[1]', '{}', '{"markets": 5}', '{"market": null}']) await env.board.webSocketMessage(his.other, odd);
  console.error = problem;
  const sells = async (heard) => {
    const all = MARKET(eves).length;
    await sell({ item: 'Leo Star Sign', signs: 3 }, eve);
    assert.deepEqual([MARKET(eves).length, his.heard.length], [all + 1, heard]);
  };
  await sells(so_far);
  await looks(env, his, version);
  await sells(so_far + 2);
  env.MINE_RATE_LIMIT = { limit: async ({ key }) => ({ success: key !== '99' }) };
  await looks(env, his, null); // he can always close it
  await sells(so_far + 2);
  await looks(env, his, version);
  assert.equal(his.heard.length, so_far + 2); // that is too often
});

test('the rest is nobody else\'s business', async () => {
  const { env, zoe, bob, eve, moai, buy, does } = await market();
  const [his, eves] = [await open(env, bob, '0.40'), await open(env, eve, '0.40')];
  const { id } = (await buy(bob, moai))[1];
  await buy(eve, moai);
  const hers = await open(env, zoe, '0.40', 1003);
  for (const line of [his, eves]) {
    const after = line.heard.slice(1);
    assert.ok(after.some(({ trades }) => trades?.[0].online)); // she is there now
    assert.ok(after.every((news) => !('collected' in news) && !('done' in news) && !('market' in news)));
  }
  await does(zoe, id, 'yes');
  for (const key of [zoe, bob]) await does(key, id, 'join', ONE);
  for (const key of [bob, zoe]) await does(key, id, 'done');
  const past = (line) => line.heard.flatMap(({ past }) => past ?? []).length;
  assert.deepEqual([past(hers), past(his), past(eves), last(eves)[0].state], [1, 1, 0, 'gone']);
});

test('a new line of who has the Market open already', async () => {
  const { env, zoe, bob, moai, scarf, sell } = await market();
  const before = new App(await ofAll(env));
  const first = async (key, version) => MARKET(await open(env, key, '0.40', version))[0];
  assert.deepEqual(await first(bob, before.version), { from: before.version, version: before.version, online: [] });
  const red = await sell({ item: 'Red X', signs: 8 });
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  const hers = await open(env, zoe, '0.40');
  const missed = await first(bob, before.version);
  assert.deepEqual([missed.from, missed.offers.map(({ id, online }) => [id, online]), missed.gone, missed.online], [before.version, [[red, true]], [moai], [4815]]);
  before.take(missed);
  assert.deepEqual(before.all, new App(await ofAll(env)).all);
  assert.deepEqual(before.all.offers.map(({ id }) => id), [red, scarf]);
  await close(env, hers);
  const { version } = before;
  for (const has of [5, 0, 'x', '-']) assert.deepEqual(await first(bob, has), { version, online: [] }); // that is too long ago, so it has to look itself
  assert.equal(await first(bob, ''), undefined); // then it's closed
});

test('a line that is silent is closed when there is something to say', async () => {
  const { env, zoe, bob, moai, sell, buy } = await market();
  const before = new App(await ofAll(env));
  const [hers, his] = [await open(env, zoe, '0.40'), await opens(env, bob)];
  await sleep(env, his, 149);
  const red = await sell({ item: 'Red X', signs: 8 });
  assert.deepEqual([his.readyState, MARKET(his).at(-1).offers.map(({ id }) => id)], [1, [red]]);
  before.take(MARKET(his).at(-1));
  await sleep(env, his, 2);
  const so_far = his.heard.length;
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  assert.deepEqual([his.readyState, his.heard.length, hers.readyState], [3, so_far, 1]);
  await close(env, his);
  const again = await open(env, bob, '0.40', before.version); // the app does that by itself, and then it didn't miss anything
  before.take(MARKET(again)[0]);
  assert.deepEqual(before.all, new App(await ofAll(env)).all);

  // The same with a trade.
  await sleep(env, hers, 151);
  const { id } = (await buy(bob, red))[1];
  assert.deepEqual([hers.readyState, last(again)[0].online], [3, false]);
  assert.deepEqual(last(await open(env, zoe, '0.40')).map((trade) => [trade.id, trade.state]), [[id, 'asked']]);
  assert.equal(last(again)[0].online, true);
});

test('who comes and goes', async () => {
  const { env, zoe, bob, eve, say } = await market();
  const his = await opens(env, bob);
  const moves = () => MARKET(his).filter(({ came, left }) => came?.length || left?.length).map(({ came, left }) => [came, left]);
  const hers = [await open(env, zoe, '0.40'), await open(env, zoe, '0.40')];
  assert.deepEqual(moves(), [[[4815], []]]);
  const eves = await open(env, eve, '0.40'); // she has nothing in the Market, so that is nobody's business
  await close(env, eves);
  await close(env, hers[0]);
  assert.equal(moves().length, 1);
  await say(zoe, { say: 'away' });
  await say(zoe, { say: 'away' });
  assert.deepEqual(moves().slice(1), [[[], [4815]]]);
  await say(zoe, { say: 'back' });
  await close(env, hers[1]);
  assert.deepEqual(moves().slice(2), [[[4815], []], [[], [4815]]]);
  const before = env.market.asked.length;
  await close(env, his);
  assert.equal(env.market.asked.length, before); // nobody is there to hear it
});

test('somebody with only things that are out is not in the Market', async () => {
  const { env, zoe, bob, moai, scarf, buy, does } = await market();
  const [his, hers] = [await opens(env, bob), await open(env, zoe, '0.40')];
  for (const offer of [moai, scarf]) await does(zoe, (await buy(bob, offer))[1].id, 'no');
  assert.deepEqual([(await ofAll(env)).offers, (await ofAll(env)).online], [[], []]);
  const before = MARKET(his).length;
  await close(env, hers);
  await open(env, zoe, '0.40');
  assert.equal(MARKET(his).length, before);
  await later(env, 16 * MINUTE);
  const { offers } = MARKET(his).at(-1);
  assert.deepEqual(offers.map(({ id, online }) => [id, online]), [[scarf, true], [moai, true]]); // and now she is there too
});

test('what goes out by itself is gone for everybody', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell, buy } = await market();
  const dan = await logIn(env, { sub: '55', name: 'Dan', preferred_username: 'dan' });
  const his = await opens(env, dan);
  const app = new App(await ofAll(env));
  let heard_so_far = MARKET(his).length;
  /** What he heard after this, and then he has the same as what is there. */
  const after = async (what) => {
    await what();
    const news = MARKET(his).slice(heard_so_far);
    heard_so_far += news.length;
    news.forEach((one) => app.take(one));
    assert.deepEqual(app.all, new App(await ofAll(env)).all);
    return [news.flatMap(({ gone = [] }) => gone).sort(), news.flatMap(({ offers = [] }) => offers.map(({ id }) => id)).sort()];
  };
  const lei = await sell({ item: 'Aries Star Sign' }, eve);
  const days = async (many) => {
    for (let i = 0; i < many; i++) {
      await later(env, DAY);
      for (const key of [zoe, dan]) await ask(env, 'GET /mine', { key }); // they use it every day, and Eve doesn't
      await once_a_day(env);
    }
  };
  assert.deepEqual(await after(() => days(13)), [[], [lei]]);
  const asked = (await buy(bob, lei))[1].id;
  assert.deepEqual(await after(() => days(2)), [[lei], []]); // two weeks without her
  assert.deepEqual(env.market.rows('trades').find(({ id }) => id === asked).state, 'gone');
  const early = await open(env, zoe, '0.40');
  assert.deepEqual(await after(() => days(17)), [[moai, scarf], []]); // and nobody wanted those for a month
  assert.deepEqual(heard(early).at(-1).you.out.map(({ why }) => why), ['month', 'month']);
  await close(env, early);
  assert.deepEqual(await after(() => ask(env, 'POST /market', { key: zoe, body: { again: moai } })), [[], [moai]]);
  await after(() => buy(bob, moai));
  const hers = await open(env, zoe, '0.40');
  await buy(bob, moai);
  assert.deepEqual(await after(() => days(4)), [[moai], []]); // she doesn't answer somebody who gives what she asks
  assert.deepEqual(heard(hers).at(-1).you.out.map(({ id, why }) => [id, why]), [[scarf, 'month'], [moai, 'silent']]);
});

test('a trade that is done comes over the line', async () => {
  const { env, zoe, bob, moai, scarf, buy, meet, does } = await market();
  const [hers, his] = [await open(env, zoe, '0.40'), await open(env, bob, '0.40')];
  const past = (line) => line.heard.flatMap(({ past }) => past ?? []);
  for (const [offer, agrees] of [[moai, true], [scarf, false]]) {
    const { id } = (await buy(bob, offer))[1];
    await meet(bob, id);
    await does(bob, id, 'done');
    assert.equal(past(his).length, agrees ? 0 : 1); // she has to say it too
    if (agrees) await does(zoe, id, 'done');
    else await later(env, 6 * MINUTE); // or nothing
  }
  for (const [line, key, me] of [[hers, zoe, 'seller'], [his, bob, 'buyer']]) {
    const { trades, done } = (await ask(env, 'GET /account', { key }))[1];
    assert.deepEqual([past(line).toReversed(), done, trades.map((one) => one.me)], [trades, 2, [me, me]]); // the same as when it asks for it
  }
});

test('a click is one trip to who you are, and one to the Market', async () => {
  const { env, zoe, bob, moai, sell, does, say } = await market();
  const all = [];
  /** This asks so many things of the database with everybody, goes to the switchboard so many times, and asks at most so many things there. */
  const takes = async (name, people, trips, questions, what) => {
    const before = [env.USERDATA.asked.length, env.trips.length, env.market.asked.length];
    await what();
    all.push(...env.USERDATA.asked.slice(before[0]).flat(), ...env.market.asked.slice(before[2]));
    const [asked, went, there] = [env.USERDATA.asked.length, env.trips.length, env.market.asked.length].map((now_, i) => now_ - before[i]);
    assert.deepEqual([asked, went], [people, trips], name);
    assert.ok(there <= questions, `${name}: ${there} questions`);
  };
  let hers, his, id;
  await takes('opening HiveHub', 1, 1, 5, async () => (hers = await open(env, zoe, '0.40')));
  await takes('and for Bob', 1, 1, 5, async () => (his = await open(env, bob, '0.40')));
  await takes('looking in the Market', 0, 1, 3, () => ask(env, 'GET /market?after=1000002'));
  await takes('looking at the prices', 0, 1, 1, () => ask(env, 'GET /prices?item=Moai'));
  await takes('looking in your account', 1, 1, 2, () => ask(env, 'GET /account?after=5', { key: bob }));
  await takes('selling something', 1, 1, 11, () => sell({ item: 'Red X' }));
  await takes('Buy', 1, 1, 15, async () => (id = (await say(bob, { offer: moai, amount: 1, signs: 5, wants: [] }))[1].id));
  await takes('Yes', 1, 1, 11, () => does(zoe, id, 'yes'));
  await takes('Join', 1, 1, 8, () => does(zoe, id, 'join', ONE));
  await takes('and for Bob', 1, 1, 9, () => does(bob, id, 'join', ''));
  await takes('being there', 1, 1, 6, () => does(bob, id, 'here', ONE));
  await takes('Done', 1, 1, 6, () => does(bob, id, 'done'));
  await takes('and for Zoë', 1, 1, 13, () => does(zoe, id, 'done'));
  assert.deepEqual([last(hers), last(his)], [[], []]);
  await takes('unlisting something', 1, 1, 8, () => ask(env, 'DELETE /market?id=3', { key: zoe }));
  await takes('an offer', 1, 1, 11, () => say(bob, { offer: 2, amount: 1, signs: 5, wants: [['Kazoo', 1, { Potential: '4/5' }], ['Kazoo', 1]], gives: { signs: 9, wants: [] } }));
  await takes('nothing newer on another computer', 1, 0, 0, () => ask(env, `GET /mine?after=${now()}`, { key: zoe }));
  await takes('something that is not an offer', 1, 0, 0, () => ask(env, 'DELETE /market?id=x', { key: zoe }));
  await takes('the same things again', 2, 0, 0, () => ask(env, 'PUT /mine', { key: zoe, body: MINE }));
  await takes('other things, and it can all stay', 2, 1, 2, () => ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { ...MINE.book, Moai: 7 } } }));
  await takes('when a time is over', 0, 0, 6, () => env.board.alarm());
  await takes('opening the Market', 0, 0, 4, () => looks(env, his, 1_000_003));
  await takes('and when everything is different', 0, 0, 3, () => looks(env, his, 0));
  await takes('somebody who is away', 1, 1, 9, () => say(zoe, { say: 'away' }));
  await takes('something new when he can see that', 1, 1, 15, () => sell({ item: 'Moai' }));
  await takes('closing the Market', 0, 0, 0, () => looks(env, his, null));
  await takes('closing HiveHub while Bob waits for her', 0, 0, 6, () => close(env, hers));
  assert.ok(heard(his).length < 12);

  // And when there is a lot more in the databases, that only matters for who wants to see all of it.
  for (const [db, tables] of [[env.market, 'offers|sellers|trades|now|faults|changed'], [env.USERDATA, 'people|logins']]) {
    const asked = [...new Set(all)].filter((words) => new RegExp(`\\b(${tables})\\b`).test(words));
    const plans = asked.flatMap((words) => {
      try {
        return db.sqlite.prepare(`EXPLAIN QUERY PLAN ${words}`).all().map(({ detail }) => detail);
      } catch {
        return []; // that one is for the other database
      }
    });
    assert.ok(plans.length > 2);
    const over = plans.filter((detail) => new RegExp(`^SCAN (${tables})\\b`).test(detail) && !/USING (COVERING )?INDEX (trades_in_time|offers_out)/.test(detail));
    assert.deepEqual(over, []);
  }
});

test('nobody can end a trade of somebody else by unlisting it', async () => {
  const { env, zoe, bob, eve, moai, buy } = await market();
  const his = await open(env, bob);
  await buy(bob, moai);
  for (const key of [bob, eve]) assert.deepEqual(await ask(env, `DELETE /market?id=${moai}`, { key }), [200, {}]);
  assert.deepEqual([last(his)[0].state, (await ofAll(env)).offers.length], ['asked', 2]);
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  assert.deepEqual([last(his)[0].state, (await ofAll(env)).offers.length], ['gone', 1]);
});
