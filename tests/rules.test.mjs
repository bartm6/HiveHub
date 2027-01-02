/* Who asks a price has to trade for that price. What happens when they don't, and that nobody can get around it or use it against
 * somebody else. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { DAY, ask, close, later, logIn, now, once_a_day, open } from './cloudflare.mjs';
import { MINE, ONE, SCARF, THEIRS, THREE, TWO, heard, last, market } from './people.mjs';

const MINUTE = 60;
const LOTS = { Moai: 9, 'Red X': 9, 'Cub Buddy Voucher': 9, 'Leo Star Sign': 9, Saturn: 9, 'Aries Star Sign': 9 };
const you = (line) => heard(line).at(-1).you ?? { away: false, wait: 0, locked: 0, warnings: 0, missed: 0, out: [] };
const out = (line) => you(line).out.map(({ item, left, why, times }) => [item, left === null ? null : Math.round(left / MINUTE), why, times]);
const states = (line) => last(line).map(({ state, fault }) => [state, fault]);
const listed = async (env) => (await ask(env, 'GET /market'))[1].offers.map((one) => one.item);
const faults = (env, thing) => env.market.rows('faults').filter((one) => one.thing === thing && one.warning === null).length;

/** The same market, with everybody's HiveHub open. */
async function everybody(more) {
  const all = await market(more);
  const [hers, his, eves] = [await open(all.env, all.zoe), await open(all.env, all.bob), await open(all.env, all.eve)];
  /** Somebody buys it. Gives the number of that trade. */
  const buys = async (key, offer) => {
    const [status, { id }] = await all.buy(key, offer);
    assert.equal(status, 200);
    return id;
  };
  return { ...all, hers, his, eves, buys };
}

test('five minutes to say yes', async () => {
  const { env, zoe, bob, moai, buys, buy, does, hers, his } = await everybody();
  const id = await buys(bob, moai);
  assert.equal(last(hers)[0].left, 300);
  const { storage } = env.board.state;
  const { setAlarm } = storage;
  storage.setAlarm = () => assert.fail('Cloudflare knows that one already, and telling it again is not for free');
  await env.board.act((all) => all.tell([4815]));
  storage.setAlarm = setAlarm;
  await later(env, 4 * MINUTE);
  assert.deepEqual([states(hers), await listed(env)], [[['asked', null]], ['Warm Scarf', 'Moai']]);
  const { version } = (await ask(env, 'GET /market'))[1];
  await later(env, 2 * MINUTE);
  assert.deepEqual([states(hers), states(his)], [[['late', 'me']], [['late', 'other']]]);
  assert.deepEqual([out(hers), await listed(env), you(hers).away], [[['Moai', 15, 'late', 1]], ['Warm Scarf'], true]);
  assert.deepEqual([last(hers)[0].times, last(his)[0].times], [1, 0]); // how often that happened is only for her
  const without = (await ask(env, `GET /market?version=${version}`))[1];
  assert.ok(without.offers); // every app hears that there is something new
  assert.deepEqual(await buy(bob, moai), [409, { error: 'sold' }]);
  const before = his.heard.length;
  await does(zoe, id, 'seen');
  assert.equal(his.heard.length, before); // that is nothing new for him
  assert.deepEqual([last(hers), last(await open(env, bob)).length, you(hers).away], [[], 1, false]); // they both have to hear it
  await does(bob, id, 'seen');
  assert.deepEqual(last(his), []);
  await later(env, 15 * MINUTE);
  assert.deepEqual([out(hers), await listed(env)], [[], ['Warm Scarf', 'Moai']]); // and there it is again
  assert.ok((await ask(env, `GET /market?version=${without.version}`))[1].offers);
});

test('closing HiveHub does not help', async () => {
  const { env, zoe, bob, moai, buys, hers, his } = await everybody();
  await buys(bob, moai);
  for (const line of [hers, his]) await close(env, line);
  await later(env, 6 * MINUTE); // there is nobody now
  assert.deepEqual([env.market.rows('trades')[0].state, await listed(env)], ['late', ['Warm Scarf']]);
  await later(env, 15 * MINUTE);
  assert.deepEqual(await listed(env), ['Warm Scarf', 'Moai']);
  assert.deepEqual(states(await open(env, zoe)), [['late', 'me']]);
});

test('saying no to your own price', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, buy, does, sell, hers, eves } = await everybody();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { Moai: 5 } } });
  const three = await sell({ item: 'Moai', amount: 3, signs: 9 });
  const wants = await buys(eve, three); // the same thing, in another listing
  for (const times of [1, 2]) {
    const id = await buys(bob, moai);
    assert.equal(last(hers).at(-1).times, times - 1);
    await does(zoe, id, 'no');
    assert.deepEqual([out(hers).sort(), await listed(env)], [[['Moai', 15, 'no', times], ['Moai', 15, 'no', times]], ['Warm Scarf']]);
    if (times === 1) assert.deepEqual([last(eves)[0].id, ...states(eves)], [wants, ['gone', null]]); // one no is enough for everybody who asked that
    assert.equal((await sell({ item: 'Moai' }), out(hers).length), 3); // and a new one has to wait too
    await ask(env, `DELETE /market?id=${you(hers).out[0].id}`, { key: zoe });
    await later(env, 14 * MINUTE);
    assert.deepEqual(await listed(env), ['Warm Scarf']);
    await later(env, 2 * MINUTE);
    assert.deepEqual([out(hers), await listed(env)], [[], ['Moai', 'Warm Scarf', 'Moai']]);
  }
  await does(zoe, await buys(eve, moai), 'no');
  assert.deepEqual([out(hers), you(hers).warnings], [[['Moai', null, 'no', 0], ['Moai', null, 'no', 0]], 1]);
  await later(env, DAY);
  assert.deepEqual(await listed(env), ['Warm Scarf']); // now it doesn't come back by itself
  const again = (id, key = zoe) => ask(env, 'POST /market', { key, body: { again: id } });
  assert.deepEqual([await again(moai, bob), await again(scarf), await again(999)], Array(3).fill([409, { error: 'gone' }]));
  assert.deepEqual((await Promise.all(['1', -1, null, 1.5, 0].map((id) => again(id)))).map(([status]) => status), Array(5).fill(400));
  assert.deepEqual([await again(moai), await again(moai)], [[200, { id: moai, left: 0 }], [409, { error: 'gone' }]]);
  assert.deepEqual(await listed(env), ['Warm Scarf', 'Moai']);
  assert.ok((await ask(env, 'GET /market'))[1].offers[1].age < 3); // it counts from now
  await does(zoe, await buys(bob, moai), 'no');
  assert.deepEqual([out(hers), you(hers).warnings], [[['Moai', null, 'no', 1], ['Moai', 15, 'no', 1]], 1]); // and it starts all over
  assert.equal((await buy(bob, scarf))[0], 200);
});

test('the last time that it went wrong counts', async () => {
  const { env, zoe, bob, eve, moai, buys, does, sell, hers } = await everybody();
  const [first, second] = [await buys(bob, moai), await buys(eve, moai)];
  await does(zoe, first, 'yes');
  await does(zoe, second, 'no');
  await later(env, 1.9 * MINUTE);
  await does(zoe, first, 'stop');
  await sell({ item: 'Moai' });
  assert.deepEqual(out(hers), [['Moai', 15, 'stopped', 2], ['Moai', 15, 'stopped', 2]]); // the new one and the one that was there
});

test('listing it again right after the third time', async () => {
  const { env, zoe, bob, moai, buys, does, hers } = await everybody();
  for (let i = 0; i < 3; i++) {
    await does(zoe, await buys(bob, moai), 'no');
    if (i < 2) await later(env, 16 * MINUTE);
  }
  const [status, { left }] = await ask(env, 'POST /market', { key: zoe, body: { again: moai } });
  assert.deepEqual([status, Math.round(left / MINUTE), out(hers), await listed(env)], [200, 15, [['Moai', 15, 'no', 0]], ['Warm Scarf']]); // otherwise the third time is easier than the first
  await later(env, 16 * MINUTE);
  assert.deepEqual(await listed(env), ['Warm Scarf', 'Moai']);
  for (let i = 0; i < 3; i++) {
    await does(zoe, await buys(bob, moai), 'no');
    await later(env, 16 * MINUTE);
  }
  assert.deepEqual([you(hers).warnings, out(hers)], [2, [['Moai', null, 'no', 0]]]); // and the warning of before still counts
});

test('too late for one of them, so it is gone for the other one', async () => {
  const { env, bob, eve, moai, buys, his, eves } = await everybody();
  await buys(bob, moai);
  await later(env, 2 * MINUTE);
  await buys(eve, moai);
  await later(env, 4 * MINUTE);
  assert.deepEqual([states(his), states(eves)], [[['late', 'other']], [['gone', null]]]);
});

test('unlisting it in place of saying no does not help', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, sell, does, hers, his } = await everybody();
  for (const key of [bob, eve]) await buys(key, moai);
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  assert.deepEqual(states(his), [['gone', 'other']]);
  await sell({ item: 'Moai' });
  assert.deepEqual([out(hers), await listed(env)], [[['Moai', 15, 'gone', 1]], ['Warm Scarf']]); // for the two of them together that is once
  await does(zoe, await buys(bob, scarf), 'yes');
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, hive: [{ ...SCARF, Beequip: 'Kazoo', Modifiers: [] }] } }); // or saying that you don't have it anymore
  await ask(env, 'PUT /mine', { key: zoe, body: MINE });
  await sell({ item: 'Warm Scarf', bee: [4, 7] });
  assert.deepEqual([out(hers).map(([item, , why]) => [item, why]), await listed(env)], [[['Warm Scarf', 'gone'], ['Moai', 'gone']], []]);
});

test('unlisting it is also a no to who wants another one of it', async () => {
  const { env, zoe, bob, eve, moai, buys, sell, his, eves } = await everybody();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { Moai: 5 } } });
  await buys(eve, await sell({ item: 'Moai', amount: 3, signs: 9 }));
  await buys(bob, moai);
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  assert.deepEqual([states(his), states(eves)], [[['gone', 'other']], [['gone', null]]]);
});

test('changing the price does not help either', async () => {
  const { env, zoe, bob, moai, buys, does, sell, hers } = await everybody();
  await later(env, 5 * MINUTE);
  const id = await buys(bob, moai);
  const change = { item: 'Moai', amount: 1, signs: 50, wants: [], instead: moai };
  assert.equal((await ask(env, 'POST /market', { key: zoe, body: change }))[0], 200);
  assert.deepEqual([last(hers)[0].signs, last(hers)[0].left > 290], [5, true]); // he asked it for the old one
  await does(zoe, id, 'no');
  assert.deepEqual([out(hers), you(hers).out[0].signs], [[['Moai', 15, 'no', 1]], 50]);
  await later(env, 16 * MINUTE);
  await sell({ item: 'Moai' });
  assert.deepEqual(env.market.rows('offers').map(({ shows, why }) => [shows, why]), Array(3).fill([0, null])); // and then it's as if nothing happened
});

/** Zoë says no three times to everything on this list, and gets a warning for each. */
async function warnings({ env, zoe, does, buys }, key, offers) {
  for (let i = 0; i < 3; i++) {
    for (const offer of offers) await does(zoe, await buys(key, offer), 'no');
    await later(env, 16 * MINUTE);
  }
}

test('five warnings close the Market', async () => {
  const all = await everybody();
  const { env, zoe, bob, eve, scarf, does, sell, buy, buys, hers, eves } = all;
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: LOTS } });
  const items = Object.keys(LOTS).slice(1);
  const offers = [];
  for (const item of items) offers.push(await sell({ item }));
  const theirs = (await ask(env, 'POST /market', { key: eve, body: { item: 'Kazoo', bee: [1, 1], amount: 1, signs: 5, wants: [] } }))[1].id;
  await warnings(all, bob, offers.slice(0, 4));
  assert.deepEqual([you(hers).warnings, you(hers).locked, (await listed(env)).length], [4, 0, 4]);
  const agreed = await buys(zoe, theirs);
  await close(env, eves);
  await does(eve, agreed, 'yes');
  const asked = await buys(eve, scarf);
  await warnings(all, bob, offers.slice(4));
  const month = 30 * DAY;
  assert.ok(you(hers).locked > month - 1000 && you(hers).locked <= month && you(hers).warnings === 0);
  assert.deepEqual([await listed(env), out(hers).filter(([, , why]) => why === 'lock').length], [['Kazoo'], 2]);
  assert.deepEqual(last(hers).filter(({ state }) => state === 'yes').map(({ id }) => id), [agreed]); // what they agreed on goes on
  assert.deepEqual(last(await open(env, eve)).map(({ id, state }) => [id, state]), [[agreed, 'yes'], [asked, 'gone']]);
  const LOCKED = [409, { error: 'locked' }];
  const put = (body) => ask(env, 'POST /market', { key: zoe, body });
  assert.deepEqual([await put({ item: 'Moai', amount: 1, signs: 5, wants: [] }), await put({ again: scarf })], [LOCKED, LOCKED]);
  await does(zoe, agreed, 'stop');
  assert.deepEqual(await buy(zoe, theirs), LOCKED);
  await ask(env, `DELETE /market?id=${offers[0]}`, { key: zoe }); // what she doesn't want to have there anymore can go
  assert.equal(you(hers).out.length, 6);

  env.market.sqlite.exec(`UPDATE sellers SET seen = ${now() - 20 * DAY}`); // staying away doesn't make it shorter
  await once_a_day(env);
  assert.deepEqual(env.market.rows('sellers').map((one) => one.name), ['Zoë']);
  await later(env, month);
  assert.deepEqual([(await put({ again: scarf }))[0], await listed(env), you(await open(env, zoe)).locked], [200, ['Warm Scarf'], 0]);
});

test('one or two people can not close the Market for somebody', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell, buys, hers } = await everybody();
  const dan = await logIn(env, { sub: '55', name: 'Dan', preferred_username: 'dan' });
  await ask(env, 'PUT /mine', { key: dan, body: THEIRS });
  await open(env, dan);
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: LOTS } });
  /** This one asks something every time that she isn't at her computer. */
  const annoys = async (key, offer, times = 3) => {
    for (let i = 0; i < times; i++) {
      await buys(key, offer);
      await later(env, 21 * MINUTE);
      await ask(env, 'POST /trades', { key: zoe, body: { say: 'back' } });
    }
  };
  for (const item of Object.keys(LOTS).slice(1)) {
    await annoys(bob, await sell({ item }));
    assert.deepEqual(out(hers)[0], [item, null, 'late', 0]);
  }
  const many = () => env.market.rows('faults').filter((one) => one.id === one.warning).length;
  assert.deepEqual([many(), you(hers).warnings, you(hers).locked], [5, 4, 0]);
  await annoys(dan, moai, 1);
  await annoys(eve, scarf);
  assert.deepEqual([many(), you(hers).warnings, you(hers).locked], [6, 4, 0]); // Dan did it only once, so that isn't a warning
  await annoys(dan, moai, 2);
  assert.ok(you(hers).locked > 0); // but when it's with everybody, it's her
});

test('who does not come', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, buy, does, hers, his, eves } = await everybody();
  const first = await buys(bob, moai);
  await does(zoe, first, 'yes');
  await does(zoe, first, 'join', ONE);
  await later(env, 14 * MINUTE);
  assert.deepEqual(states(hers), [['yes', null]]); // on hold, so he can still come
  await does(zoe, first, 'join', ONE);
  assert.ok(last(hers)[0].left <= MINUTE && last(hers)[0].left === last(hers)[0].ends); // but there are no two minutes anymore
  await later(env, 2 * MINUTE);
  assert.deepEqual([states(hers), states(his)], [[['missed', 'other']], [['missed', 'me']]]);
  assert.deepEqual([await listed(env), you(hers).out], [['Warm Scarf', 'Moai'], []]); // that isn't her fault
  assert.ok(you(his).away && you(his).wait > 14 * MINUTE && you(his).wait <= 15 * MINUTE);
  assert.deepEqual(await buy(bob, scarf), [409, { error: 'wait' }]);
  await later(env, 15 * MINUTE);

  const second = await buys(eve, moai);
  await does(zoe, second, 'yes');
  await does(eve, second, 'join', TWO);
  await later(env, 16 * MINUTE);
  assert.deepEqual([states(eves), out(hers).map(([, , why]) => why), await listed(env), you(eves).wait], [[['missed', 'other']], ['missed'], ['Warm Scarf'], 0]); // and this is
  await later(env, 16 * MINUTE);

  await ask(env, 'POST /trades', { key: zoe, body: { say: 'back' } });
  await does(zoe, await buys(eve, moai), 'yes');
  await later(env, 16 * MINUTE);
  assert.deepEqual([last(eves).at(-1).fault, last(hers).at(-1).fault, you(eves).away, you(hers).away], ['both', 'both', true, true]);
  assert.ok(you(eves).wait > 0 && out(hers)[0][3] === 2);
});

test('who stops', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, does, hers, his, eves } = await everybody();
  await does(zoe, await buys(bob, scarf), 'yes');
  await does(bob, last(his)[0].id, 'stop');
  assert.deepEqual([states(hers), await listed(env), you(his).wait], [[['stopped', 'other']], ['Warm Scarf', 'Moai'], 15 * MINUTE]);
  await does(zoe, last(hers)[0].id, 'seen');
  const id = await buys(eve, moai);
  await does(zoe, id, 'yes');
  await does(eve, id, 'join', '');
  await later(env, 3 * MINUTE);
  await does(eve, id, 'stop'); // Zoë didn't come, so Eve doesn't have to wait any longer
  assert.deepEqual([states(hers), you(eves).wait, out(hers)], [[['stopped', 'me']], 0, [['Moai', 15, 'stopped', 1]]]);
});

test('a no to your own price always counts', async () => {
  for (const says of [['no'], ['yes', 'stop']]) {
    const { env, zoe, bob, moai, buys, buy, does, hers, his } = await everybody();
    await close(env, his);
    const id = await buys(bob, moai);
    assert.deepEqual([last(hers)[0].left, last(hers)[0].online], [null, false]); // he isn't there, so she has time
    for (const one of says) await does(zoe, id, one);
    assert.deepEqual([out(hers), await listed(env)], [[['Moai', 15, says.at(-1) === 'no' ? 'no' : 'stopped', 1]], ['Warm Scarf']]);
    assert.deepEqual(states(await open(env, bob)), [[says.at(-1) === 'no' ? 'no' : 'stopped', 'other']]);
    await later(env, 16 * MINUTE);
    assert.equal((await buy(bob, moai, { gives: { signs: 5, wants: [] } }))[0], 200); // and he can still offer something
  }
  const { env, zoe, bob, eve, moai, scarf, buys, buy, does, hers, eves } = await everybody();
  await close(env, hers);
  const id = await buys(bob, scarf);
  await does(zoe, id, 'yes');
  await does(bob, id, 'stop'); // she isn't there, so he doesn't have to wait for her
  assert.deepEqual([(await buy(bob, scarf))[0], env.market.rows('faults')], [200, []]);

  const offer = (await buy(eve, moai, { gives: { signs: 3, wants: [] } }))[1].id; // that isn't her price
  const line = await open(env, zoe);
  await does(zoe, await buys(bob, moai), 'no');
  assert.deepEqual([states(eves), out(line)], [[['asked', null]], [['Moai', 15, 'no', 1]]]); // so she can still take that
  await close(env, eves);
  for (const one of ['yes', 'stop']) await does(zoe, offer, one);
  assert.deepEqual([out(line), last(await open(env, eve))[0].fault], [[['Moai', 15, 'no', 1]], null]);
  await does(bob, last(line).at(-1).id, 'stop');
  await buy(eve, scarf, { gives: { signs: 1, wants: [] } });
  await ask(env, `DELETE /market?id=${scarf}`, { key: zoe });
  assert.equal(env.market.rows('faults').length, 1); // and unlisting it is fine too then
});

test('what is no reason to let somebody wait', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell, buys, does, hers, his } = await everybody();
  const kazoo = await sell({ item: 'Kazoo', bee: [1, 1] }, eve);
  await does(eve, await buys(bob, kazoo), 'yes');
  const id = await buys(bob, moai);
  assert.equal(last(hers)[0].left, 300); // Bob agreed with Eve, but Zoë can answer him
  await close(env, his);
  await does(zoe, id, 'yes'); // and she agreed with Bob, but he isn't there
  await buys(eve, scarf);
  assert.deepEqual(last(hers).map(({ left }) => left), [null, 300]);
});

test('when the time is over, but the alarm did not go yet', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, say, meet, hers, his } = await everybody();
  const together = await buys(bob, moai);
  await meet(bob, together);
  env.board.state.alarm = null;
  await later(env, 15 * MINUTE + 1);
  await say(bob, { trade: together, say: 'again' });
  await env.board.alarm();
  assert.deepEqual(states(his), [['failed', 'nobody']]);
  const asked = await buys(eve, scarf);
  env.board.state.alarm = null;
  await later(env, 5 * MINUTE + 1);
  for (const what of ['yes', 'no']) assert.deepEqual(await say(zoe, { trade: asked, say: what }), [409, { error: 'gone' }]);
  await env.board.alarm();
  assert.deepEqual(states(hers).at(-1), ['late', 'me']);
  // What is out is back in the Market at that moment, and then it isn't out anymore
  assert.deepEqual(out(hers), [['Warm Scarf', 15, 'late', 1], ['Moai', 10, 'failed', 1]]);
  env.board.state.alarm = null;
  await later(env, 15 * MINUTE + 1);
  assert.deepEqual([out(await open(env, zoe)), (await listed(env)).length], [[], 2]);
});

test('three times in a row for who does not come', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, buy, sell, does, trades, hers, his } = await everybody();
  for (let i = 0; i < 5; i++) {
    const id = await buys(bob, i % 2 ? moai : scarf);
    await does(zoe, id, 'yes');
    if (i === 4) await buys(bob, moai); // he asks for something else too
    await does(bob, id, 'stop');
    await does(zoe, id, 'seen');
    if (i < 4) await later(env, DAY);
    if (i === 1) await trades(bob, await sell({ item: 'Moai' })); // that went well, so it starts all over
    assert.deepEqual([you(his).missed, you(his).warnings], [[1, 0], [0, 0], [1, 0], [2, 0], [0, 1]][i]);
  }
  assert.deepEqual([you(his).wait, last(his), last(hers), await listed(env)], [DAY, [], [], ['Warm Scarf', 'Moai']]);
  await later(env, 23 * 60 * MINUTE);
  assert.deepEqual(await buy(bob, moai), [409, { error: 'wait' }]);
  await later(env, 61 * MINUTE);
  assert.equal((await buy(bob, moai))[0], 200);
  assert.equal((await buy(eve, moai))[0], 200);
});

test('they both came, but it is not done', async () => {
  const { env, bob, eve, moai, scarf, buys, buy, does, meet, hers, his, eves } = await everybody();
  await meet(bob, await buys(bob, moai));
  assert.ok(last(his)[0].ends > 890);
  await later(env, 16 * MINUTE);
  assert.deepEqual([states(hers), states(his)], [[['failed', 'nobody']], [['failed', 'nobody']]]);
  assert.deepEqual([out(hers), you(his).wait, you(hers).away, you(his).away], [[['Moai', 15, 'failed', 1]], 0, false, false]);
  await later(env, 15 * MINUTE);
  const id = await buys(bob, moai);
  await meet(bob, id);
  await does(bob, id, 'stop'); // now he doesn't want it anymore, so she doesn't have to miss it
  assert.deepEqual([states(hers).at(-1), out(hers), await listed(env)], [['stopped', 'nobody'], [], ['Warm Scarf', 'Moai']]);
  assert.deepEqual(await buy(bob, scarf), [409, { error: 'twice' }]); // that was the second time today
  const third = await buys(eve, moai);
  await meet(eve, third);
  await does(eve, third, 'stop');
  assert.deepEqual([out(hers), you(hers).warnings, states(eves)], [[['Moai', null, 'stopped', 0]], 1, []]); // but with three of them there is something wrong
  await later(env, DAY);
  assert.equal((await buy(bob, scarf))[0], 200);
});

test('trying it in another server', async () => {
  const { env, zoe, bob, moai, buys, does, say, meet, hers, his } = await everybody();
  const id = await buys(bob, moai);
  await meet(bob, id);
  assert.equal(last(hers)[0].server, ONE);
  await later(env, 5 * MINUTE);
  await does(bob, id, 'again');
  const about = (line) => last(line).map(({ state, server, joined, ready, again, left }) => [state, server, joined, ready, again, left]);
  assert.deepEqual([about(hers), about(his)], [[['yes', null, false, true, true, 120]], [['yes', null, true, false, true, 120]]]);
  assert.ok(last(hers)[0].ends <= 600); // it's still the same quarter of an hour
  assert.deepEqual(await say(zoe, { trade: id, say: 'join', server: ONE }), [200, { server: null }]); // not that one again
  await does(zoe, id, 'meet', THREE);
  assert.equal(last(his)[0].server, THREE);
  await does(bob, id, 'done');
  await Promise.all([does(zoe, id, 'again'), does(bob, id, 'again')]); // both at the same time
  assert.deepEqual([last(his)[0].state, last(his)[0].said], ['meeting', null]);
  await later(env, 9 * MINUTE);
  await does(zoe, id, 'again');
  assert.ok(last(his)[0].left <= 60 && last(his)[0].left === last(his)[0].ends); // there is not more time than that
  await later(env, 61);
  assert.deepEqual(states(his), [['missed', 'me']]);
  assert.equal((await say(bob, { trade: id, say: 'again' }))[0], 409);
});

test('they both have to say that it is done', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, does, say, meet, hers, his, eves } = await everybody();
  const id = await buys(bob, moai);
  await meet(bob, id);
  await does(zoe, id, 'done');
  await later(env, 60);
  await does(zoe, id, 'done'); // twice isn't both
  assert.deepEqual([last(his)[0].said, last(his)[0].state, last(his)[0].left <= 240], ['other', 'meeting', true]);
  assert.deepEqual(await say(zoe, { trade: id, say: 'not done' }), [409, { error: 'gone' }]); // that is for him to say
  await does(bob, id, 'not done');
  assert.deepEqual([last(hers)[0].said, last(hers)[0].left, last(hers)[0].state, env.market.rows('worth')], [null, null, 'meeting', []]);
  await does(bob, id, 'done');
  await later(env, 4 * MINUTE);
  assert.equal(last(hers)[0].said, 'other');
  await later(env, 2 * MINUTE); // she doesn't answer that, so it's right
  assert.deepEqual([states(hers), states(his), await listed(env)], [[['done', null]], [], ['Warm Scarf']]);

  const other = await buys(eve, scarf);
  await meet(eve, other);
  await later(env, 14 * MINUTE);
  await does(eve, other, 'done');
  await later(env, 2 * MINUTE);
  await env.board.alarm();
  assert.equal(last(hers).at(-1).state, 'meeting'); // she still has to say whether that is right
  await does(zoe, other, 'not done'); // the time was over in the meantime
  await later(env, 2);
  assert.deepEqual([states(eves), out(hers).map(([, , why]) => why)], [[['failed', 'nobody']], ['failed']]);
});

test('somebody who sleeps', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, does, sell, hers, his, eves } = await everybody();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: LOTS } });
  const others = [];
  for (const item of ['Red X', 'Saturn']) others.push(await sell({ item }));
  await buys(bob, moai);
  await later(env, 10);
  for (const offer of [scarf, ...others]) await buys(eve, offer);
  await later(env, 8 * 60 * MINUTE);
  assert.deepEqual([states(hers).map(([state]) => state), last(eves).map(({ online, left }) => [online, left])], [['late', 'asked', 'asked', 'asked'], Array(3).fill([false, null])]);
  assert.equal(env.market.rows('faults').length, 1); // that is only once, whatever they ask
  assert.deepEqual([(await ask(env, 'GET /market'))[1].online, (await listed(env)).length], [[], 4]);
  const more = await buys(bob, others[0]);
  await later(env, 60 * MINUTE);
  assert.deepEqual([last(his).at(-1).id, last(his).at(-1).state, last(his).at(-1).online], [more, 'asked', false]);
  await ask(env, 'POST /trades', { key: zoe, body: { say: 'back' } });
  assert.deepEqual([last(hers).slice(1).map(({ left }) => left), last(his).at(-1).online, (await ask(env, 'GET /market'))[1].online], [Array(4).fill(300), true, [4815]]);
  await does(zoe, more, 'yes');

  await ask(env, 'POST /trades', { key: bob, body: { say: 'away' } }); // his macro plays, so he can't see it
  assert.equal(last(hers).at(-1).online, false);
  await ask(env, 'POST /trades', { key: bob, body: { say: 'back' } });
  assert.equal(last(hers).at(-1).online, true);
});

test('saying that you are away does not stop the clock', async () => {
  const { env, zoe, bob, moai, buys, hers } = await everybody();
  await buys(bob, moai);
  await ask(env, 'POST /trades', { key: zoe, body: { say: 'away' } });
  await later(env, 6 * MINUTE);
  assert.deepEqual(out(hers).map(([, , why]) => why), ['late']);
});

test('questions wait while you trade', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, does, meet, hers, his } = await everybody();
  const [first, second] = [await buys(bob, moai), await buys(eve, scarf)];
  await later(env, 4 * MINUTE);
  await meet(bob, first);
  const left = () => last(hers).at(-1).left;
  assert.equal(left(), null);
  await later(env, 10 * MINUTE);
  await does(zoe, first, 'done');
  assert.equal(left(), null); // Bob can still say that it isn't
  await does(bob, first, 'done');
  assert.deepEqual([left(), last(hers).at(-1).id], [300, second]); // and then she gets all of the time again
  await does(zoe, second, 'no');
  assert.deepEqual([out(hers)[0][0], last(his)], ['Warm Scarf', []]);
});

test('who wants something that is promised, is the next one', async () => {
  const { env, zoe, bob, eve, moai, buys, does, meet, hers, eves } = await everybody();
  const [first, second] = [await buys(bob, moai), await buys(eve, moai)];
  await does(zoe, first, 'yes');
  assert.equal(last(eves)[0].left, null);
  await does(zoe, first, 'join', ONE);
  await later(env, 10 * MINUTE);
  assert.deepEqual([states(eves), last(eves)[0].left], [[['asked', null]], null]);
  await does(bob, first, 'stop');
  assert.equal(last(eves)[0].left, 300);
  await meet(eve, second);
  await does(eve, second, 'done');
  await does(zoe, second, 'done');
  assert.deepEqual([await listed(env), out(hers)], [['Warm Scarf'], []]);
});

test('it is not done yet, so the others have to wait again', async () => {
  const { zoe, bob, eve, moai, scarf, buys, does, meet, hers, eves } = await everybody();
  const [first, second] = [await buys(bob, moai), await buys(eve, scarf)];
  await meet(bob, first);
  await does(zoe, second, 'yes');
  assert.equal(last(eves)[0].left, null);
  await does(bob, first, 'done');
  assert.equal(last(eves)[0].left, 120);
  await does(eve, second, 'join', '');
  await does(zoe, first, 'not done');
  assert.deepEqual([last(eves)[0].left, last(eves)[0].ends, last(eves)[0].joined, last(hers).length], [null, null, false, 2]);
});

test('what is on hold waits too when one of them trades with somebody else', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, does, say, meet, hers, his } = await everybody();
  const first = await buys(bob, moai);
  await does(zoe, first, 'yes');
  await does(zoe, first, 'join', ONE);
  await later(env, 10 * MINUTE);
  const second = await buys(eve, scarf);
  assert.equal(last(hers).at(-1).left, null); // first the one that she agreed with
  await meet(eve, second);
  assert.equal((await say(bob, { trade: first, say: 'join', server: '' }))[0], 409); // now he is there, but she can't come
  await later(env, 10 * MINUTE);
  assert.deepEqual([states(his), env.market.rows('faults')], [[['yes', null]], []]);
  for (const who of [eve, zoe]) await does(who, second, 'done');
  assert.deepEqual([last(his)[0].left, last(his)[0].ends], [120, 900]);
});

test('two people who failed twice on one day', async () => {
  const { env, zoe, bob, eve, moai, scarf, buys, buy, does } = await everybody();
  const kazoo = (await ask(env, 'POST /market', { key: eve, body: { item: 'Kazoo', bee: [1, 1], amount: 1, signs: 5, wants: [] } }))[1].id;
  const fails = async (key, offer) => {
    const id = await buys(bob, offer);
    await does(key, id, 'yes');
    await does(bob, id, 'stop');
    await later(env, 16 * MINUTE);
  };
  await fails(zoe, scarf);
  await fails(eve, kazoo);
  assert.equal((await buy(bob, moai))[0], 200); // that was once with each of them
});

test('in a row', async () => {
  const { env, zoe, bob, eve, sell, buys, does, trades, hers } = await everybody();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { Moai: 40 } } });
  const no = async (key) => {
    const offer = await sell({ item: 'Moai' });
    await later(env, 16 * MINUTE);
    await does(zoe, await buys(key, offer), 'no');
    await later(env, 16 * MINUTE);
    return offer;
  };
  for (let i = 0; i < 5; i++) await no(bob);
  assert.deepEqual([faults(env, 'Moai'), you(hers).warnings], [2, 1]);
  await trades(bob, await sell({ item: 'Moai' }));
  assert.deepEqual([faults(env, 'Moai'), you(hers).warnings], [0, 1]); // she sold one, but the warning stays
  for (let i = 0; i < 2; i++) await no(eve);
  await trades(bob, await sell({ item: 'Moai' }));
  assert.equal(faults(env, 'Moai'), 2); // but not again to the same one, because that can be her own second account
  await trades(eve, await sell({ item: 'Moai' }));
  assert.equal(faults(env, 'Moai'), 0);
  await later(env, 31 * DAY);
  await no(eve);
  await trades(bob, await sell({ item: 'Moai' }));
  assert.equal(faults(env, 'Moai'), 0); // after a month that is fine again
});

test('for who wants to buy something it is the same', async () => {
  const { env, zoe, bob, say, does, hers, his } = await everybody();
  const want = async (what) => (await ask(env, 'POST /market', { key: bob, body: { buying: true, amount: 1, signs: 5, wants: [], ...what } }))[1].id;
  const [any, good, moai] = [await want({ item: 'Warm Scarf' }), await want({ item: 'Warm Scarf', about: { Potential: '1/5' } }), await want({ item: 'Moai' })];
  const { id } = (await say(zoe, { offer: any, amount: 1, signs: 5, wants: [], bee: [4, 7] }))[1];
  assert.deepEqual([last(his)[0].left, last(hers)[0].asked], [300, true]);
  await does(bob, id, 'no');
  assert.deepEqual([out(his).map(([item, left, why]) => [item, left, why]), (await ask(env, 'GET /market'))[1].wanted.map((one) => one.id)], [Array(2).fill(['Warm Scarf', 15, 'no']), [moai]]);
  assert.deepEqual([you(his).out.map((one) => one.id), await listed(env)], [[good, any], ['Warm Scarf', 'Moai']]); // what Zoë sells has nothing to do with it
  await does(bob, (await say(zoe, { offer: moai, amount: 1, signs: 5, wants: [] }))[1].id, 'yes');
  await later(env, 16 * MINUTE);
  assert.deepEqual([states(his), you(hers).wait > 0, out(his).some(([item]) => item === 'Moai')], [[['missed', 'both']], true, true]);
});

test('nobody wants it, or you never answer', async () => {
  const { env, zoe, bob, eve, moai, scarf, sell, buy, buys, does, hers, his, eves } = await everybody();
  await close(env, hers);
  const red = await sell({ item: 'Red X' });
  await buy(bob, moai);
  assert.deepEqual([last(his)[0].left, last(his)[0].online], [null, false]);
  await buy(eve, scarf, { gives: { signs: 1, wants: [] } }); // she doesn't have to say something to that
  await does(zoe, await buys(eve, red), 'yes'); // and this one she did answer
  await close(env, eves);
  await later(env, 2 * DAY);
  await once_a_day(env);
  assert.deepEqual(await listed(env), ['Red X', 'Warm Scarf', 'Moai']);
  await later(env, 2 * DAY);
  await once_a_day(env);
  assert.deepEqual([await listed(env), env.market.rows('trades'), env.market.rows('faults')], [['Red X', 'Warm Scarf'], [], []]);
  await later(env, 27 * DAY);
  env.market.sqlite.exec(`UPDATE sellers SET seen = ${now()}`);
  await once_a_day(env);
  const line = await open(env, zoe);
  assert.deepEqual([await listed(env), out(line)], [[], [['Red X', null, 'month', 0], ['Warm Scarf', null, 'month', 0], ['Moai', null, 'silent', 0]]]);
  assert.equal((await ask(env, 'POST /market', { key: zoe, body: { again: scarf } }))[0], 200);
  await once_a_day(env);
  assert.deepEqual(await listed(env), ['Warm Scarf']); // now it has a month again
});

test('the clock of somebody else goes on', async () => {
  const { env, zoe, bob, eve, moai, buy, sell, does, hers, his } = await everybody();
  await buy(bob, moai);
  const aries = await sell({ item: 'Aries Star Sign' }, eve);
  await later(env, 100);
  await buy(bob, aries);
  await later(env, 201); // Zoë is too late now
  assert.deepEqual(states(hers), [['late', 'me']]);
  assert.deepEqual(last(his).map(({ state, left }) => [state, left]), [['late', null], ['asked', 99]]);
  // Of two times that it went wrong, the last one counts for how long it's out
  await later(env, 7 * MINUTE);
  await does(zoe, last(hers)[0].id, 'seen');
  const second = (await buy(eve, await sell({ item: 'Red X' })))[1].id;
  await does(zoe, second, 'no');
  assert.deepEqual(out(hers).map(([item, left]) => [item, left]), [['Red X', 15], ['Moai', 8]]);
  await ask(env, `DELETE /market?id=${moai}`, { key: zoe });
  await sell({ item: 'Moai' });
  assert.deepEqual(out(hers)[0].slice(0, 2), ['Moai', 8]);
});

test('what went wrong is forgotten after a month', async () => {
  const all = await everybody();
  await warnings(all, all.bob, [all.moai]);
  await later(all.env, 29 * DAY);
  assert.equal(you(await open(all.env, all.zoe)).warnings, 1);
  await later(all.env, 2 * DAY);
  assert.equal(you(await open(all.env, all.zoe)).warnings, 0);
  await once_a_day(all.env);
  assert.deepEqual(all.env.market.rows('faults'), []);
});

test('after a problem with the database it goes on', async () => {
  const { env, bob, moai, buys, hers } = await everybody();
  await buys(bob, moai);
  env.market.exec = () => assert.fail('the database has a problem');
  await assert.rejects(later(env, 6 * MINUTE));
  delete env.market.exec;
  await env.board.alarm(); // Cloudflare tries that again by itself
  assert.deepEqual(states(hers), [['late', 'me']]);
});
