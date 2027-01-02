/* Buying something: what both people hear, and that nobody can do something that isn't theirs to do. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { Switchboard } from '../worker/index.js';
import { startClocks } from '../worker/trades.js';
import { DAY, ask, close, later, logIn, now, once_a_day, open, sleep } from './cloudflare.mjs';
import { BAD, GOOD, MINE, ONE, SCARF, THEIRS, THREE, TWO, heard, last, market } from './people.mjs';

test('from Buy to a trade', async () => {
  const { env, zoe, bob, scarf, buy, say } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  assert.deepEqual([last(hers), last(his)], [[], []]);
  const [status, { id }] = await buy(bob, scarf, { bees: [[3, 1], [1, 1]] });
  assert.equal(status, 200);
  const on_scarf = { Potential: '1/5', Modifiers: ['+26% Energy'], Waxes: 0, WaxKinds: [] };
  const gives = [['Kazoo', 1, GOOD], ['Kazoo', 1, BAD]]; // exactly what he gives
  const together = { left: 300, ends: null, joined: false, ready: false, here: false, again: false, said: null, fault: null, times: 0 };
  const about = { id, server: null, offer: scarf, item: 'Warm Scarf', about: on_scarf, amount: 1, signs: 5, wants: gives, offered: false, asks: null, online: true, ...together };
  const for_zoe = { ...about, me: 'seller', asked: false, other: 99, name: 'Bob', username: 'bob', rep: 0 };
  const for_bob = { ...about, me: 'buyer', asked: true, other: 4815, name: 'Zoë', username: 'zoe_bees', rep: 0 };
  const about_time = (seconds) => seconds && Math.round(seconds / 5) * 5;
  const without_age = (trades) => trades.map(({ age, left, ends, ...rest }) => (assert.ok(age >= 0 && age < 3), { ...rest, left: about_time(left), ends: about_time(ends) }));
  assert.deepEqual(without_age(last(hers)), [{ ...for_zoe, state: 'asked' }]);
  assert.deepEqual(without_age(last(his)), [{ ...for_bob, state: 'asked' }]);

  assert.equal((await say(zoe, { trade: id, say: 'yes' }))[0], 200);
  const both = { state: 'yes', left: 120, ends: 900 };
  assert.deepEqual([without_age(last(hers)), without_age(last(his))], [[{ ...for_zoe, ...both }], [{ ...for_bob, ...both }]]);
  assert.deepEqual(await say(bob, { trade: id, say: 'join', server: TWO }), [200, { server: null }]); // nobody goes anywhere yet
  assert.deepEqual(without_age(last(hers)), [{ ...for_zoe, ...both, ready: true }]);
  assert.deepEqual(without_age(last(his)), [{ ...for_bob, ...both, joined: true }]);
  assert.deepEqual(await say(zoe, { trade: id, say: 'join', server: ONE }), [200, { server: ONE }]); // so he goes to her
  const meeting = { ...both, state: 'meeting', server: ONE, joined: true, ready: true };
  assert.deepEqual(without_age(last(hers)), [{ ...for_zoe, ...meeting }]);
  assert.deepEqual(without_age(last(his)), [{ ...for_bob, ...meeting, here: true }]);
  assert.equal((await say(bob, { trade: id, say: 'here', server: ONE }))[0], 200);
  assert.equal(last(hers)[0].here, true);

  assert.equal((await say(zoe, { trade: id, say: 'done' }))[0], 200);
  assert.deepEqual([last(hers), last(his)].map(([{ state, said, left }]) => [state, said, about_time(left)]), [['meeting', 'me', 300], ['meeting', 'other', 300]]);
  assert.equal((await ask(env, 'GET /market'))[1].offers.length, 2);
  assert.equal((await say(bob, { trade: id, say: 'done' }))[0], 200); // he has to say it too
  assert.deepEqual([last(hers), last(his)], [[], []]);
  assert.deepEqual((await ask(env, 'GET /market'))[1].offers.map((one) => one.item), ['Moai']);
  assert.equal((await say(bob, { trade: id, say: 'seen' }))[0], 200);
  await close(env, his);
  assert.deepEqual(last(await open(env, bob)), []);
  assert.deepEqual(env.market.rows('trades').map(({ state, seller_name, buyer_name, item }) => [state, seller_name, buyer_name, item]), [['done', 'Zoë', 'Bob', 'Warm Scarf']]);
});

test('who goes to whom', async () => {
  for (const [hers, his, server] of [[ONE, TWO, ONE], [ONE, '', ONE], ['', TWO, TWO], ['', '', null], [undefined, undefined, null], ['x', `${TWO}&launchData=x`, null]]) {
    for (const first of ['zoe', 'bob']) {
      const { env, zoe, bob, moai, buy, say } = await market();
      const [her, him] = [await open(env, zoe), await open(env, bob)];
      const { id } = (await buy(bob, moai))[1];
      await say(zoe, { trade: id, say: 'yes' });
      const clicks = [[zoe, hers], [bob, his]].map(([who, where]) => () => say(who, { trade: id, say: 'join', server: where }));
      if (first === 'bob') clicks.reverse();
      assert.deepEqual(await clicks[0](), [200, { server: null }]);
      assert.deepEqual([last(her)[0].state, last(him)[0].state], ['yes', 'yes']);
      assert.deepEqual(await clicks[1](), [200, { server }]); // the buyer to the seller, whoever was first
      assert.deepEqual([last(her)[0].server, last(him)[0].server, last(her)[0].state], [server, server, 'meeting']);
      if (server) continue;
      const looks = await Promise.all([say(bob, { trade: id, say: 'meet', server: TWO, was: null }), say(zoe, { trade: id, say: 'meet', server: THREE, was: null })]);
      const { server: found } = last(her)[0]; // both look for one, and the first one counts
      assert.ok([TWO, THREE].includes(found));
      assert.deepEqual(looks, [[200, { server: found }], [200, { server: found }]]);
    }
  }
});

test('there was no room in that server', async () => {
  const { env, zoe, bob, moai, buy, say } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const { id } = (await buy(bob, moai))[1];
  await say(zoe, { trade: id, say: 'yes' });
  for (const [who, server] of [[zoe, ONE], [bob, TWO]]) await say(who, { trade: id, say: 'join', server });
  assert.deepEqual([last(hers)[0].here, last(his)[0].here], [false, true]);
  assert.deepEqual(await say(bob, { trade: id, say: 'meet', server: THREE, was: ONE }), [200, { server: THREE }]);
  assert.deepEqual([last(hers)[0].server, last(hers)[0].here, last(his)[0].here], [THREE, false, false]); // now she has to go there too
  for (const who of [zoe, bob]) await say(who, { trade: id, say: 'here', server: THREE });
  assert.deepEqual([last(hers)[0].here, last(his)[0].here], [true, true]);
});

test('two minutes to click Join', async () => {
  const { env, zoe, bob, moai, buy, say } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const { id } = (await buy(bob, moai))[1];
  await say(zoe, { trade: id, say: 'yes' });
  await say(bob, { trade: id, say: 'join', server: TWO });
  await later(env, 100);
  const again = await open(env, zoe); // HiveHub starts again on her computer. That gives no more time
  assert.ok(last(again)[0].left <= 20 && last(again)[0].left > 0 && last(again)[0].ready);
  await say(bob, { trade: id, say: 'join', server: TWO }); // and this doesn't either
  assert.deepEqual([last(his)[0].left <= 20, startClocks(env.board.market, [id])], [true, []]);
  env.market.sqlite.exec(`UPDATE trades SET until = ${now() + 1}`);
  await say(bob, { trade: id, say: 'join', server: TWO }); // his app said just now that the time is over
  assert.deepEqual([last(his)[0].left > 100, last(hers)[0].ready], [true, true]);
  await later(env, 150); // and now it's too late
  await say(zoe, { trade: id, say: 'join', server: ONE });
  const about = ({ state, joined, ready, left }) => [state, joined, ready, Math.round(left / 5) * 5];
  assert.deepEqual([about(last(hers)[0]), about(last(his)[0])], [['yes', true, false, 120], ['yes', false, true, 120]]); // so he has to click it again
  assert.deepEqual(await say(bob, { trade: id, say: 'join', server: TWO }), [200, { server: ONE }]);
  assert.deepEqual(await say(bob, { trade: id, say: 'join', server: TWO }), [200, { server: ONE }]); // twice is once
});

test('the two minutes only start when both are there', async () => {
  const { env, zoe, bob, moai, buy, say } = await market();
  const hers = await open(env, zoe);
  const { id } = (await buy(bob, moai))[1];
  await say(zoe, { trade: id, say: 'yes' });
  assert.deepEqual([last(hers)[0].state, last(hers)[0].left, last(hers)[0].online], ['yes', null, false]);
  const his = await open(env, bob);
  assert.deepEqual([his, hers].map((line) => [last(line)[0].online, last(line)[0].left > 110]), [[true, true], [true, true]]);
  await later(env, 500);
  await close(env, his);
  assert.ok(last(await open(env, bob))[0].left < 0); // and not again every time that he opens HiveHub
});

test('one trade at a time', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, say } = await market();
  const [hers, , eves] = [await open(env, zoe), await open(env, bob), await open(env, eve)];
  const [first, second] = [(await buy(bob, moai))[1].id, (await buy(eve, scarf))[1].id];
  const about = (line) => last(line).map(({ id, state, joined, ready, left }) => [id, state, joined, ready, left !== null]);
  assert.deepEqual(about(hers), [[first, 'asked', false, false, true], [second, 'asked', false, false, true]]);
  await say(zoe, { trade: first, say: 'yes' });
  assert.deepEqual(about(hers), [[first, 'yes', false, false, true], [second, 'asked', false, false, false]]); // Eve's question can wait
  await say(zoe, { trade: second, say: 'yes' }); // but she can answer it already
  for (const trade of [first, second]) await say(zoe, { trade, say: 'join', server: ONE }); // she goes with who is first
  assert.deepEqual(about(hers), [[first, 'yes', true, false, true], [second, 'yes', true, false, true]]);
  await say(bob, { trade: first, say: 'join', server: TWO });
  assert.deepEqual(about(hers), [[first, 'meeting', true, true, true], [second, 'yes', false, false, false]]);
  assert.deepEqual(about(eves), [[second, 'yes', false, false, false]]); // she has to wait
  await close(env, eves);
  const again = await open(env, eve);
  assert.deepEqual(about(again), [[second, 'yes', false, false, false]]);
  await say(bob, { trade: first, say: 'done' }); // for her that is enough to go on
  assert.deepEqual(about(again), [[second, 'yes', false, false, true]]);
  assert.deepEqual(about(hers), [[first, 'meeting', true, true, true], [second, 'yes', false, false, true]]);
  await say(zoe, { trade: first, say: 'done' });
  assert.deepEqual(about(hers), [[second, 'yes', false, false, true]]);
  assert.deepEqual(['server', 'until', 'ends', 'said', 'seller_at', 'buyer_at'].map((name) => env.market.rows('trades')[0][name]), Array(6).fill(null)); // nobody has to know that anymore
});

test('the next one does not wait forever', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, say } = await market();
  const [hers, his, eves] = [await open(env, zoe), await open(env, bob), await open(env, eve)];
  const [first, second] = [(await buy(bob, moai))[1].id, (await buy(eve, scarf))[1].id];
  for (const trade of [first, second]) await say(zoe, { trade, say: 'yes' });
  for (const who of [zoe, bob]) await say(who, { trade: first, say: 'join', server: ONE });
  await later(env, 800);
  assert.deepEqual([last(hers).length, last(his)[0].state, last(eves)[0].left], [2, 'meeting', null]);
  await later(env, 120); // nobody said that it's done
  assert.deepEqual([last(his)[0].state, last(eves)[0].state, last(eves)[0].left > 90], ['failed', 'yes', true]);
});

test('an app that does not know Join', async () => {
  const { env, zoe, bob, moai, buy, say } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const { id } = (await buy(bob, moai))[1];
  await say(zoe, { trade: id, say: 'yes' });
  assert.deepEqual(await say(bob, { trade: id, say: 'meet', server: ONE }), [200, { server: ONE }]);
  assert.deepEqual([last(hers)[0].state, last(hers)[0].joined, last(his)[0].joined], ['meeting', false, false]); // so nobody goes there by itself
  assert.deepEqual(await say(zoe, { trade: id, say: 'join', server: TWO }), [200, { server: ONE }]);
  assert.deepEqual(await say(zoe, { trade: id, say: 'meet', server: TWO }), [200, { server: ONE }]); // he was faster, so she goes there
});

test('all of it happens, or nothing', async (t) => {
  t.mock.method(console, 'error', () => {});
  const { env, zoe, bob, moai, buy, say } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const { id } = (await buy(bob, moai))[1];
  /** From now on there is a problem with what has these words in it. */
  const breaks = (words) => {
    delete env.market.exec;
    const { exec } = env.market;
    if (words) env.market.exec = (said, ...values) => (words.test(said) ? assert.fail('there is a problem') : exec.call(env.market, said, ...values));
  };
  const before = [hers.heard.length, his.heard.length];
  for (const words of [/INSERT INTO faults/, /UPDATE offers SET why/, /state = 'gone', tell = NULLIF/]) {
    breaks(words);
    assert.deepEqual(await say(zoe, { trade: id, say: 'no' }), [500, { error: 'something went wrong' }]);
    breaks();
    const [one] = env.market.rows('trades');
    assert.deepEqual([one.state, one.fault, env.market.rows('faults'), env.market.rows('offers').map(({ shows }) => shows)], ['asked', null, [], [0, 0]], String(words));
  }
  assert.deepEqual([hers.heard.length, his.heard.length], before); // and nobody heard something that didn't happen
  breaks(/AS seller_rep/);
  assert.equal((await say(zoe, { trade: id, say: 'yes' }))[0], 200); // this is only what they hear about it
  assert.equal(last(his)[0].state, 'asked');
  breaks();
  await env.board.act((all) => all.tell([99])); // the next one just works
  assert.equal(last(his)[0].state, 'yes');
});

test('selling what somebody wants', async () => {
  const { env, zoe, bob, eve, say, does } = await market();
  const want = async (key, what) => (await ask(env, 'POST /market', { key, body: { buying: true, amount: 1, signs: 5, wants: [], ...what } }))[1].id;
  const [scarf, moai] = [await want(bob, { item: 'Warm Scarf' }), await want(bob, { item: 'Moai', amount: 3 })];
  const [good, warm] = [await want(eve, { item: 'Warm Scarf', about: { Potential: '2/5' } }), await want(eve, { item: 'Warm Scarf', about: { Modifiers: ['+27% Energy'] } })];
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const answer = (key, offer, more) => say(key, { offer, amount: 1, signs: 5, wants: [], ...more });
  for (const better of [good, warm]) assert.deepEqual(await answer(zoe, better, { bee: [4, 7] }), [409, { error: 'too few stars' }]);
  assert.equal((await answer(zoe, scarf, { bee: [4, 7], gives: { signs: 1, wants: [] } }))[0], 400); // that is only for a buyer
  for (const bee of [undefined, [1, 1], 'x']) assert.deepEqual(await answer(zoe, scarf, { bee }), [409, { error: 'not yours' }]);
  assert.deepEqual(await answer(eve, moai, { amount: 3 }), [409, { error: 'not yours' }]); // she doesn't have any
  assert.deepEqual(await answer(zoe, scarf, { bee: [4, 7], signs: 4 }), [409, { error: 'changed' }]);

  const [status, { id }] = await answer(zoe, scarf, { bee: [4, 7] });
  assert.equal(status, 200);
  assert.deepEqual((await answer(zoe, scarf, { bee: [4, 7] }))[1], { id });
  const only = ({ me, asked, state, name, item, about }) => [me, asked, state, name, item, about?.Modifiers];
  assert.deepEqual(only(last(hers)[0]), ['seller', true, 'asked', 'Bob', 'Warm Scarf', ['+26% Energy']]); // he sees which one it is
  assert.deepEqual(only(last(his)[0]), ['buyer', false, 'asked', 'Zoë', 'Warm Scarf', ['+26% Energy']]);
  for (const what of ['yes', 'no', 'done', 'meet']) assert.deepEqual(await say(zoe, { trade: id, say: what, server: ONE }), [409, { error: 'gone' }]);
  assert.deepEqual(await say(bob, { trade: id, say: 'stop' }), [409, { error: 'gone' }]); // that is what no is for
  await does(bob, id, 'yes');
  for (const what of ['join', 'done']) for (const who of [bob, zoe]) await does(who, id, what);
  assert.deepEqual([last(hers), (await ask(env, 'GET /market'))[1].wanted.map((one) => one.id)], [[], [warm, good, moai]]);

  const { id: no } = (await answer(zoe, moai, { amount: 3 }))[1];
  await say(bob, { trade: no, say: 'no' }); // it's his own price, so now it's out for a while
  assert.equal(last(hers)[0].state, 'no');
  assert.deepEqual(await answer(zoe, moai, { amount: 3 }), [409, { error: 'sold' }]);
  await say(zoe, { trade: no, say: 'seen' });
  await later(env, 16 * 60);
  assert.equal((await answer(zoe, moai, { amount: 3 }))[0], 200);
  await ask(env, `DELETE /market?id=${moai}`, { key: bob });
  assert.deepEqual([last(hers).map((one) => one.state), last(his)], [['gone'], []]);
});

test('rep', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, trades, sell: put } = await market();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { Moai: 40 } } });
  const sell = () => put({ item: 'Moai', signs: 1 });
  const trade = async (key, offer) => {
    await trades(key, offer);
    return (await ask(env, 'GET /market'))[1].offers[0].rep;
  };
  const changes = () => env.market.rows('changed').length;
  await sell();
  const before = changes();
  assert.equal(await trade(bob, moai), 1);
  assert.equal(changes() - before, 3); // that is on all of her listings
  assert.equal(await trade(bob, scarf), 1);
  assert.equal(changes() - before, 4); // the same person, so only this one is gone
  assert.equal(await trade(eve, await sell()), 2);
  const his = await open(env, bob);
  await buy(bob, await sell());
  assert.equal(last(his).at(-1).rep, 2);
  env.market.sqlite.exec('DELETE FROM sellers'); // she was gone for a while
  await sell();
  assert.equal((await ask(env, 'GET /market'))[1].offers[0].rep, 2);
});

/** The same market, and a quick way to sell something there and to say that it's done. */
async function practice() {
  const all = await market();
  const { env, zoe, trades: done } = all;
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, hive: [SCARF, ...THEIRS.hive], book: { Moai: 40, 'Red X': 9 } } });
  const sell = (what) => all.sell({ item: 'Moai', signs: 0, ...what });
  const sold = async (item) => (await ask(env, `GET /prices?item=${encodeURIComponent(item)}`))[1].sold.map(([age, ...rest]) => (assert.ok(age >= 0 && age < 3), rest));
  const worth = () => Object.fromEntries(env.market.rows('worth').map(({ item, signs }) => [item, Math.round(signs * 100) / 100]));
  return { ...all, sell, done, sold, worth };
}

test('what you sold and bought', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, say, sell, done } = await practice();
  const mine = async (key, after = 0) => (await ask(env, `GET /account${after ? `?after=${after}` : ''}`, { key }))[1];
  const { since } = env.USERDATA.rows('people').find((one) => one.id === 99);
  assert.deepEqual(await mine(bob), { since, trades: [], done: 0 });
  await done(bob, scarf, { gives: { signs: 3, wants: [['Kazoo', 1, [1, 1]]] } });
  await done(bob, moai);
  await buy(bob, await sell({ signs: 9 })); // that isn't done
  await say(zoe, { trade: (await buy(eve, await sell({ signs: 8 })))[1].id, say: 'no' });
  env.market.sqlite.exec(`UPDATE trades SET changed = id * 100 WHERE state = 'done'`);

  const about = { Potential: '1/5', Modifiers: ['+26% Energy'], Waxes: 0, WaxKinds: [] };
  const [first, second] = [{ id: 1, at: 100, item: 'Warm Scarf', about, amount: 1, signs: 3, wants: [['Kazoo', 1, BAD]] }, { id: 2, at: 200, item: 'Moai', about: null, amount: 1, signs: 5, wants: [] }];
  const [to_bob, from_zoe] = [{ me: 'seller', other: 99, name: 'Bob', username: 'bob' }, { me: 'buyer', other: 4815, name: 'Zoë', username: 'zoe_bees' }];
  assert.deepEqual((await mine(bob)).trades, [{ ...second, ...from_zoe }, { ...first, ...from_zoe }]); // the newest first
  assert.deepEqual((await mine(zoe)).trades, [{ ...second, ...to_bob }, { ...first, ...to_bob }]);
  assert.deepEqual((await mine(eve)).trades, []);
  assert.equal((await ask(env, 'GET /account'))[0], 401);

  // An app that has those already only gets what came after it. The last second counts too, because there can be another one in that.
  assert.deepEqual(await mine(bob, 101), { since, trades: [{ ...second, ...from_zoe }], done: 2 });
  assert.deepEqual([(await mine(bob, 200)).trades.length, (await mine(bob, 201)).trades.length, (await mine(zoe, 'x')).trades.length], [1, 0, 2]);
  const many = async (key) => heard(await open(env, key))[0].done; // and with this an app knows whether it has all of them
  assert.deepEqual([await many(zoe), await many(eve)], [2, 0]);
});

test('what something sold for', async () => {
  const { env, zoe, bob, moai, scarf, buy, say, sell, done, sold, worth } = await practice();
  assert.deepEqual(await sold('Moai'), []);
  await done(bob, moai);
  await buy(bob, await sell({ signs: 9 })); // nobody said that this one is done
  await done(bob, await sell({ signs: 1, wants: [['Leo Star Sign', 2]], amount: 2 })); // those are Star Signs too
  assert.equal(worth().Moai, 3.25); // the first one was 5, and these two are 1.5 each
  await done(bob, await sell({ signs: 30 }), { gives: { signs: 20, wants: [] } }); // what he really paid
  assert.deepEqual(await sold('Moai'), [[1, 0, 5, 5, []], [2, 0, 3, 1, [['Leo Star Sign', 2]]], [1, 0, 20, 20, []]]);
  await done(bob, scarf, { gives: { signs: 4, wants: [] } });
  assert.deepEqual(await sold('Warm Scarf'), [[1, 1, 4, 4, []]]);
  env.market.sqlite.exec(`UPDATE trades SET changed = ${now() - 5 * DAY}, tell = 4815 WHERE item = 'Warm Scarf'`);
  const trades = last(await open(env, zoe)); // she only opens HiveHub days later
  await say(zoe, { trade: trades.find((one) => one.item === 'Warm Scarf').id, say: 'seen' });
  assert.equal(Math.round((await ask(env, 'GET /prices?item=Warm%20Scarf'))[1].sold[0][0] / DAY), 5); // it was done before that
  for (const wrong of ['', '?item=', '?item=Something', '?item=constructor']) assert.equal((await ask(env, `GET /prices${wrong}`))[0], 400);
  const plan = env.market.sqlite.prepare(`EXPLAIN QUERY PLAN SELECT changed FROM trades WHERE item = 'Moai' AND state = 'done' ORDER BY id DESC LIMIT 500`).all();
  assert.match(plan.map((one) => one.detail).join(), /^SEARCH trades USING INDEX trades_done \(item=\?\)$/); // it doesn't have to go over all trades
});

test('what the items in a price are worth', async (t) => {
  const { env, bob, moai, sell, done, sold, worth } = await practice();
  await done(bob, await sell({ item: 'Red X', signs: 2, wants: [['Kazoo', 1, { Potential: '4/5' }]] })); // nobody knows what a Kazoo is worth
  assert.deepEqual([await sold('Red X'), worth()], [[], {}]);
  const unknown = async (item) => (await ask(env, `GET /prices?item=${encodeURIComponent(item)}`))[1].unknown;
  assert.deepEqual([await unknown('Red X'), await unknown('Moai')], [['Kazoo'], []]);
  await done(bob, await sell({ item: 'Kazoo', bee: [1, 1], signs: 3 })); // now they do, of one with 1 star
  assert.deepEqual([await sold('Red X'), worth()], [[[1, 0, 5, 2, [['Kazoo', 1]]]], { Kazoo: 3, 'Kazoo 1': 3 }]);
  assert.deepEqual(await unknown('Red X'), []);
  await done(bob, await sell({ item: 'Kazoo', bee: [2, 1], signs: 11 }));
  assert.deepEqual(worth(), { Kazoo: 7, 'Kazoo 1': 3, 'Kazoo 4': 11 });
  assert.deepEqual(await sold('Red X'), [[1, 0, 13, 2, [['Kazoo', 1]]]]); // and with 4 stars it's worth more
  await done(bob, await sell({ item: 'Red X', signs: 1, wants: [['Kazoo', 1]] }), { bees: [[1, 1]] });
  assert.deepEqual((await sold('Red X')).at(-1), [1, 0, 4, 1, [['Kazoo', 1]]]);
  assert.equal(worth()['Red X'], 4); // it only counts what was known when they traded

  await done(bob, moai, { gives: { signs: 6, wants: [] } });
  await ask(env, 'PUT /mine', { key: bob, body: { ...THEIRS, book: { ...THEIRS.book, 'Red X': 5, Moai: 5 } } });
  await done(bob, await sell({ item: 'Kazoo', bee: [3, 1], signs: 1, wants: [['Red X', 2], ['Moai', 1]] }));
  assert.deepEqual((await sold('Kazoo')).at(-1), [1, 4, 15, 1, [['Red X', 2], ['Moai', 1]]]); // 1 + 2 x 4 + 6
  const before = await sold('Kazoo');
  for (const signs of [50, 50, 50]) await done(bob, await sell({ signs }), { gives: { signs: 30, wants: [] } });
  assert.deepEqual([worth().Moai, await sold('Kazoo')], [24, before]); // what they paid then doesn't change by that
  for (let i = 0; i < 9; i++) await done(bob, await sell({ signs: 4 }));
  assert.ok(worth().Moai > 4 && worth().Moai < 8); // the newest ones say the most

  t.mock.method(console, 'error', () => {});
  env.market.sqlite.exec('DROP TABLE worth');
  await done(bob, await sell({ signs: 5 })); // and a problem with this never stops a trade
});

test('who has HiveHub open', async () => {
  const { env, zoe, bob, moai, scarf, buy } = await market();
  const online = async (version = 0) => (await ask(env, `GET /market?version=${version}`))[1].online;
  assert.deepEqual(await online(), []);
  const his = await open(env, bob);
  assert.deepEqual(await online(), []); // he doesn't sell anything, so that's nobody's business
  const hers = [await open(env, zoe), await open(env, zoe)]; // two computers
  assert.deepEqual([await online(), await online(3)], [[4815], [4815]]);
  await buy(bob, moai);
  assert.equal(last(his)[0].online, true);
  await close(env, hers[0]);
  assert.deepEqual([last(his)[0].online, await online()], [true, [4815]]);
  await close(env, hers[1]);
  assert.deepEqual([last(his)[0].online, await online()], [false, []]);
  const again = await open(env, zoe); // the message waited for her
  assert.deepEqual([heard(again).length, last(again)[0].state, last(his)[0].online], [1, 'asked', true]);
  await ask(env, 'POST /trades', { key: bob, body: { say: 'away' } });
  assert.equal(last(again)[0].online, false);
  await buy(bob, scarf); // that is a click, so he is there
  assert.deepEqual(last(again).map(({ online }) => online), [true, true]);
  await ask(env, 'POST /trades', { key: bob, body: { trade: last(his)[1].id, say: 'stop' } });
  await sleep(env, again);
  assert.deepEqual(await online(), []);
  await open(env, zoe);
  assert.deepEqual(await online(), [4815]);
});

test('you can only buy it when you have what they ask', async () => {
  const { env, bob, moai, scarf, buy } = await market();
  const NO = [409, { error: 'not yours' }];
  const has = async (more) => ask(env, 'PUT /mine', { key: bob, body: { ...THEIRS, ...more } });
  for (const bees of [[[1, 1], [2, 1]], [[2, 1], [2, 1]], [[2, 1], [4, 1]]]) assert.deepEqual(await buy(bob, scarf, { bees }), NO); // not good enough, twice the same, and not there
  for (const bees of [[], [1], 'x', [[1, 'x']]]) assert.equal((await buy(bob, scarf, { bees }))[0], bees.length ? 400 : 200, JSON.stringify(bees));
  await ask(env, 'POST /trades', { key: bob, body: { trade: 1, say: 'stop' } });
  await has({ book: { 'Leo Star Sign': 3, 'Aries Star Sign': 1, Moai: 9 } });
  assert.deepEqual([await buy(bob, moai), await buy(bob, scarf)], [NO, NO]); // 5 Star Signs, and he has 4
  await has({ book: { 'Leo Star Sign': 3, 'Aries Star Sign': 2 }, hive: [] });
  assert.deepEqual([await buy(bob, scarf), (await buy(bob, moai))[0]], [NO, 200]);
  const nothing = await logIn(env, { sub: '55', name: 'New', preferred_username: 'new' }); // never collected anything
  assert.deepEqual(await buy(nothing, moai), NO);
});

test('an offer to the seller', async () => {
  const { env, zoe, bob, eve, scarf, buy, say, does, meet } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  const offer = (signs, ...wants) => buy(bob, scarf, { gives: { signs, wants } });
  for (const [signs, ...wants] of [[0], [-1], [1, ['Kazoo', 1, { Potential: '4/5' }]], [1, ['x', 1]]]) assert.equal((await offer(signs, ...wants))[0], 400);
  for (const [signs, ...wants] of [[101], [0, ['Moai', 1]], [1, ['Kazoo', 1, [1, 2]]]]) assert.deepEqual(await offer(signs, ...wants), [409, { error: 'not yours' }]);
  assert.deepEqual(await buy(bob, scarf, { signs: 4, gives: { signs: 3, wants: [] } }), [409, { error: 'changed' }]); // it's about what he saw

  const [status, { id }] = await offer(3, ['Kazoo', 1, [1, 1]]);
  assert.equal(status, 200);
  const only = ({ me, state, left, offered, signs, wants, offer: about }) => [me, state, left, offered, signs, wants, about];
  assert.deepEqual(only(last(hers)[0]), ['seller', 'asked', null, true, 3, [['Kazoo', 1, BAD]], scarf]); // she can take her time for that
  assert.deepEqual(only(last(his)[0]), ['buyer', 'asked', null, true, 3, [['Kazoo', 1, BAD]], scarf]);
  const listing = (await ask(env, 'GET /market'))[1].offers.find((one) => one.id === scarf);
  assert.deepEqual([last(hers)[0].asks, listing.wants.length], [{ signs: 5, wants: listing.wants }, 2]); // so that she sees what it was
  assert.equal((await offer(4))[1].id, id); // first she has to say something
  assert.deepEqual((await ask(env, 'GET /market'))[1].offers.find((one) => one.id === scarf).signs, 5); // that stays the price for everybody

  const SAID_NO = [409, { error: 'said no' }];
  await say(zoe, { trade: id, say: 'no' });
  assert.deepEqual(await offer(3, ['Kazoo', 1, [1, 1]]), SAID_NO);
  for (const signs of [4, 5]) await say(zoe, { trade: (await offer(signs))[1].id, say: 'no' }); // something else is fine
  assert.deepEqual(await offer(6), SAID_NO); // but not all day long
  assert.equal((await ask(env, 'GET /market'))[1].offers.length, 2); // that wasn't her own price, so she can say no to it
  assert.equal((await buy(bob, scarf))[0], 200); // and he can still pay what she asks
  await open(env, eve);
  assert.equal((await buy(eve, scarf, { gives: { signs: 6, wants: [] } }))[0], 200);
  const { id: hers_now } = last(hers).at(-1);
  await meet(eve, hers_now);
  for (const who of [zoe, eve]) await does(who, hers_now, 'done');
  assert.deepEqual([last(his).map((one) => one.state).at(-1), (await ask(env, 'GET /market'))[1].offers.map((one) => one.item)], ['gone', ['Moai']]);
  assert.equal(last(his).at(-1).asks, null); // that isn't there anymore
});

test('another price just before you press Buy', async () => {
  const { env, bob, scarf, buy } = await market();
  for (const old of [{ signs: 4 }, { amount: 2 }, { wants: [] }, { wants: undefined }]) assert.deepEqual(await buy(bob, scarf, old), [409, { error: 'changed' }]);
  assert.equal(env.market.rows('trades').length, 0);
});

test('stopping', async () => {
  const { env, zoe, bob, moai, scarf, buy, does } = await market();
  const [hers, his] = [await open(env, zoe), await open(env, bob)];
  let { id } = (await buy(bob, moai))[1];
  await does(bob, id, 'stop'); // before she said something
  assert.deepEqual([last(hers), last(his)], [[], []]);
  for (const [who, line] of [[zoe, his], [bob, hers]]) {
    ({ id } = (await buy(bob, who === zoe ? moai : scarf))[1]);
    await does(zoe, id, 'yes');
    await does(who, id, 'stop');
    assert.deepEqual(last(line).map(({ state, fault }) => [state, fault]), [['stopped', 'other']]);
    assert.deepEqual(last(line === hers ? his : hers), []);
    await does(who === zoe ? bob : zoe, id, 'seen');
  }
  assert.deepEqual((await ask(env, 'GET /market'))[1].offers.map((one) => one.id), [scarf]); // what she didn't want to sell after all is out for a while
});

test('asking and taking it back, over and over', async () => {
  const { env, zoe, bob, moai, scarf, buy, does } = await market();
  const hers = await open(env, zoe);
  for (let i = 0; i < 3; i++) await does(bob, (await buy(bob, moai))[1].id, 'stop');
  assert.deepEqual(await buy(bob, moai), [409, { error: 'too often' }]);
  assert.equal((await buy(bob, scarf))[0], 200); // that is something else
  assert.equal(last(hers).length, 1);
  await later(env, 16 * 60);
  assert.equal((await buy(bob, moai))[0], 200);
});

test('another server', async () => {
  const { env, zoe, bob, moai, buy, say, meet } = await market();
  for (const who of [zoe, bob]) await open(env, who);
  const { id } = (await buy(bob, moai))[1];
  await meet(bob, id);
  assert.deepEqual(await say(zoe, { trade: id, say: 'meet', server: TWO, was: ONE }), [200, { server: TWO }]); // Roblox brought her somewhere else
  assert.deepEqual(await say(bob, { trade: id, say: 'meet', server: THREE, was: ONE }), [200, { server: TWO }]);
  await later(env, 1000); // a quarter of an hour later it's over
  assert.deepEqual(await say(bob, { trade: id, say: 'meet', server: THREE, was: TWO }), [409, { error: 'gone' }]);
});

test('only what is yours to say, at the right moment', async () => {
  const { env, zoe, bob, eve, moai, buy, say, does } = await market();
  assert.deepEqual(await buy(zoe, moai), [409, { error: 'sold' }]); // it's her own
  assert.deepEqual(await buy(bob, 999), [409, { error: 'sold' }]);
  const { id } = (await buy(bob, moai))[1];
  const GONE = [409, { error: 'gone' }];
  const nobody = async (people, ...all) => {
    const before = env.market.rows('trades');
    for (const who of people) for (const what of all) assert.deepEqual(await say(who, { trade: id, say: what, server: ONE }), GONE, what);
    assert.deepEqual(env.market.rows('trades'), before);
  };
  const EVERYTHING = ['yes', 'no', 'stop', 'join', 'again', 'meet', 'here', 'done', 'not done'];
  await nobody([bob], 'yes', 'no');
  await nobody([zoe], 'stop');
  await nobody([zoe, bob], 'join', 'again', 'meet', 'here', 'done', 'not done');
  await nobody([eve], ...EVERYTHING);
  await does(zoe, id, 'yes');
  await nobody([zoe, bob], 'yes', 'no', 'join', 'again', 'meet', 'here', 'done', 'not done'); // they aren't both there yet
  for (const who of [zoe, bob]) await open(env, who);
  await nobody([zoe, bob], 'yes', 'no', 'here', 'done', 'not done');
  await nobody([eve], ...EVERYTHING);
  await later(env, 130);
  await nobody([eve], ...EVERYTHING); // she can't give them more time either
  await does(bob, id, 'meet', ONE);
  await nobody([zoe, bob], 'yes', 'no', 'not done');
  await nobody([eve], ...EVERYTHING);
  for (const body of [{}, [], { offer: '1' }, { trade: id }, { trade: id, say: 'toString' }, { trade: `${id}`, say: 'yes' }, { trade: `${id}`, say: 'join' }, { trade: id, say: 'meet' }, { trade: id, say: 'here' }, { trade: id, say: 'meet', server: 'x' }, { trade: id, say: 'meet', server: `${ONE}&launchData=x` }, { say: 'join' }, { trade: id, say: 'back' }, { trade: id, say: 'away' }]) {
    assert.equal((await say(bob, body))[0], 400, JSON.stringify(body));
  }
  assert.equal((await ask(env, 'POST /trades', { body: { offer: moai } }))[0], 401);
  assert.equal(env.market.rows('trades')[0].state, 'meeting');
  assert.equal(await open(env, 'x'.repeat(64)), 401);
  assert.equal((await ask(env, 'GET /line', { key: bob }))[0], 426);
});

test('the offer is gone', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, does, meet } = await market();
  const [his, hers] = [await open(env, bob), await open(env, eve)];
  await open(env, zoe);
  const buys = async (key, offer) => (await buy(key, offer))[1].id;
  const [first, second, third] = [await buys(bob, moai), await buys(eve, moai), await buys(eve, scarf)];
  assert.equal(await buys(eve, moai), second); // twice is once
  await meet(bob, first);
  const gone = () => last(hers).map(({ id, state, fault }) => [id, state, fault]);
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { 'Red X': 1 } } }); // Bob got it already, and she didn't say that yet
  assert.deepEqual(gone(), [[second, 'gone', null], [third, 'asked', null]]);
  assert.equal(last(his)[0].state, 'meeting'); // they are together already
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, hive: [{ Column: 1, Row: 1, Bee: 'Rad' }] } }); // that scarf isn't there anymore
  assert.deepEqual(gone(), [[second, 'gone', null], [third, 'gone', 'other']]); // that is something else, because nobody gets that now
  for (const who of [bob, zoe]) await does(who, first, 'done');

  const other = await market(); // it's sold to somebody else
  const eves = await open(other.env, other.eve);
  const { id } = (await other.buy(other.eve, other.moai))[1];
  await other.trades(other.bob, other.moai);
  assert.deepEqual(last(eves).map((one) => [one.id, one.state, one.fault]), [[id, 'gone', null]]);
  assert.deepEqual(other.env.market.rows('faults'), []);
});

test('not everything at the same time, and not forever', async () => {
  const { env, zoe, bob, moai, buy, does, sell, trades } = await market();
  await ask(env, 'PUT /mine', { key: zoe, body: { ...MINE, book: { Moai: 40 } } });
  await trades(bob, moai);
  const said = [];
  for (let i = 0; i < 12; i++) said.push(await buy(bob, await sell({ item: 'Moai', signs: 1 })));
  assert.deepEqual(said.map(([status]) => status), [...Array(10).fill(200), 409, 409]);
  await does(zoe, said[0][1].id, 'no');
  await later(env, 4 * DAY);
  await once_a_day(env);
  assert.deepEqual(env.market.rows('trades').map((one) => one.state), ['done']);
});

test('the seller is gone for two weeks', async () => {
  const { env, bob, moai, buy } = await market();
  await buy(bob, moai);
  env.market.sqlite.exec(`UPDATE sellers SET seen = ${now() - 15 * DAY}`);
  await once_a_day(env);
  assert.deepEqual(env.market.rows('trades').map(({ state, fault }) => [state, fault]), [['gone', null]]);
  assert.deepEqual([env.market.rows('offers'), env.market.rows('faults')], [[], []]); // and nobody did something wrong
});

test('nobody can trade with themselves', async () => {
  const { env, zoe, moai, scarf, buy, say } = await market();
  const wanted = (await ask(env, 'POST /market', { key: zoe, body: { item: 'Moai', buying: true, amount: 1, signs: 0, wants: [['Red X', 1]] } }))[1].id;
  const SOLD = [409, { error: 'sold' }];
  assert.deepEqual([await buy(zoe, moai), await buy(zoe, scarf, { gives: { signs: 0, wants: [['Moai', 1]] } })], [SOLD, SOLD]);
  assert.deepEqual(await say(zoe, { offer: wanted, amount: 1, signs: 0, wants: [['Red X', 1]] }), SOLD);
  assert.deepEqual(env.market.rows('trades'), []);
});

test('what was only a test is gone', async () => {
  const { env, zoe, bob, eve, moai, scarf, buy, trades, sell } = await market();
  await trades(bob, moai); // that is a real one
  await buy(eve, scarf);
  const before = env.market.rows('trades');
  assert.deepEqual(before.map(({ state, seller, buyer }) => [state, seller, buyer]), [['done', 4815, 99], ['asked', 4815, 66]]);
  // Until version 0.46 people could trade with themselves. Some of those were done, some went wrong, and one was still going on.
  const add = (table, one) => env.market.sqlite.prepare(`INSERT INTO ${table} (${Object.keys(one)}) VALUES (${Object.keys(one).map(() => '?')})`).run(...Object.values(one));
  for (const [i, state] of ['done', 'meeting', 'late'].entries()) add('trades', { ...before[0], id: 50 + i, state, buyer: 4815, buyer_name: 'Zoë', buyer_username: 'zoe_bees', signs: 9999 });
  const swap = { ...before[0], id: 60, item: 'Red X', signs: 0, wants: '[["Moai",1]]' };
  add('trades', swap); // and what somebody else really gave for this was worth as much as that
  for (const other of [4815, 99]) add('faults', { person: 4815, other, thing: 'Moai', why: 'late', at: now(), sure: 1 });
  env.market.sqlite.exec('UPDATE worth SET signs = 9999');
  env.market.sqlite.exec('UPDATE trades SET worth = 9999');
  env.market.sqlite.exec('DELETE FROM steps WHERE step = 2');
  new Switchboard(env.board.state, env); // and then the new code is there
  const real = [...before, swap].map((one) => ({ ...one, worth: null }));
  assert.deepEqual(['trades', 'faults', 'worth'].map((table) => env.market.rows(table)), [real, [], []]);
  assert.deepEqual(env.market.rows('offers').map(({ id }) => id), [scarf]); // what is in the Market stays
  const [[, moais], [, crosses]] = [await ask(env, 'GET /prices?item=Moai'), await ask(env, 'GET /prices?item=Red%20X')];
  assert.deepEqual([moais.sold.map(([, ...rest]) => rest), moais.unknown], [[[1, 0, 5, 5, []]], []]); // and so does what somebody else really paid
  assert.deepEqual([crosses.sold, crosses.unknown], [[], ['Moai']]);
  assert.equal((await ask(env, 'GET /account', { key: zoe }))[1].done, 2);
  await trades(bob, await sell({ item: 'Red X', signs: 3 }));
  assert.deepEqual(env.market.rows('worth'), [{ item: 'Red X', signs: 3, trades: 1 }]);
});

test('when the switchboard has a problem, the rest still works', async (t) => {
  t.mock.method(console, 'error', () => {});
  const { env, bob, moai, buy } = await market();
  const works = env.SWITCHBOARD;
  env.SWITCHBOARD = { idFromName: () => assert.fail('it does not answer') };
  const key = await logIn(env, { sub: '99', name: 'Bobby', preferred_username: 'bob' });
  assert.deepEqual(await ask(env, 'GET /mine?after=9999999999', { key }), await ask(env, 'GET /mine?after=9999999999', { key: bob }));
  assert.equal((await ask(env, 'PUT /mine', { key, body: { ...THEIRS, age: 0, stack: {} } }))[0], 200);
  for (const way of ['GET /market', 'GET /prices?item=Moai', 'GET /account', `DELETE /market?id=${moai}`]) {
    assert.deepEqual(await ask(env, way, { key }), [500, { error: 'something went wrong' }], way);
  }
  await once_a_day(env).catch(() => {}); // Cloudflare writes that down
  env.SWITCHBOARD = works;
  assert.equal((await buy(key, moai))[0], 200);
});
