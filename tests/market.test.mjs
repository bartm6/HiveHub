/* The Market on Cloudflare: only what you have, for a price of Star Signs and items, and nothing that somebody made up. */
import assert from 'node:assert/strict';
import test from 'node:test';
import { Switchboard } from '../worker/index.js';
import { answerWith, bonusOf, paid } from '../worker/market.js';
import needs from './needs.json' with { type: 'json' };
import { DAY, Lines, ask, later, logIn, looks, now, once_a_day, open, place } from './cloudflare.mjs';

const SCARF = {
  Column: 4, Row: 7, Bee: 'Rad', Level: 16, Beequip: 'Warm Scarf', BeequipLevel: 5, BeequipColor: 'Any', Potential: '1/5', OnlyFor: ['Rad'],
  Modifiers: ['+29% Convert Amount (28+1)', '+26% Energy', '[Hive Bonus] +1.5% Red Field Capacity'], Waxes: 1, WaxKinds: ['Soft Wax'],
}; // prettier-ignore
const KAZOO = { Column: 1, Row: 1, Bee: 'Honey', Level: 9, Beequip: 'Kazoo', Potential: '3/5', Modifiers: ['+Ability: Melody'], Waxes: 0, WaxKinds: [] };
const ON_KAZOO = { Potential: '3/5', Modifiers: ['+Ability: Melody'], Waxes: 0, WaxKinds: [] };
const BOOK = { Moai: 3, 'Leo Star Sign': 1, 'Cub Buddy Voucher': 2 };
const mine = (more = {}) => ({ age: 0, hive: [SCARF, KAZOO], book: BOOK, stack: null, ...more });
const OTHER = { sub: '99', name: 'Bob', preferred_username: 'bob' };
const MINUTE = 60;

/** Somebody who is logged in and collected this. */
async function somebody(env, who, things = mine()) {
  const key = await logIn(env, who);
  assert.equal((await ask(env, 'PUT /mine', { key, body: things }))[0], 200);
  return key;
}
const price = (signs, ...wants) => ({ signs, wants });
const sell = async (env, key, what) => ask(env, 'POST /market', { key, body: { amount: 1, ...price(2), ...what } });
const offers = async (env) => (await ask(env, 'GET /market'))[1].offers;

test('everybody sees what somebody sells', async () => {
  const env = place();
  assert.deepEqual(await ask(env, 'GET /market'), [200, { version: 1_000_000, online: [], offers: [], wanted: [] }]);
  const key = await somebody(env);
  const [status, { id }] = await sell(env, key, { item: 'Moai', amount: 2, ...price(3, ['Kazoo', 1], ['Aries Star Sign', 2]) });
  assert.equal(status, 200);
  const [found] = await offers(env);
  assert.ok(found.age >= 0 && found.age < 3 && found.fixed > 297 && found.fixed <= 300);
  delete found.age;
  delete found.fixed;
  assert.deepEqual(found, {
    id, item: 'Moai', about: null, amount: 2, signs: 3, wants: [['Kazoo', 1], ['Aries Star Sign', 2]], seller: 4815, name: 'Zoë', username: 'zoe_bees', rep: 0,
  }); // prettier-ignore
});

test('a beequip with what is on it', async () => {
  const env = place();
  const key = await somebody(env);
  const [, { id }] = await sell(env, key, { item: 'Warm Scarf', bee: [4, 7] });
  const [found] = await offers(env);
  assert.deepEqual(found.about, { Potential: '1/5', Modifiers: SCARF.Modifiers, Waxes: 1, WaxKinds: ['Soft Wax'] });
  assert.deepEqual(await sell(env, key, { item: 'Warm Scarf', bee: [4, 7] }), [409, { error: 'gone' }]); // only once
  for (const bee of [undefined, [1, 1], [4, 8], 'x']) {
    assert.deepEqual(await sell(env, key, { item: 'Warm Scarf', bee }), [409, { error: 'gone' }]);
  }
  await later(env, 5 * MINUTE);
  await ask(env, 'PUT /mine', { key, body: mine({ hive: [SCARF, { ...SCARF, Column: 5, Potential: '5/5' }] }) });
  const change = (bee) => sell(env, key, { item: 'Warm Scarf', bee, signs: 9, instead: id });
  assert.deepEqual([await change([5, 7]), await change([4, 7])], [[409, { error: 'gone' }], [200, { id }]]); // only its price, because this one is another scarf
});

test('an app that has the newest offers does not get them again', async () => {
  const env = place();
  const key = await somebody(env);
  const { version } = (await ask(env, 'GET /market'))[1];
  assert.deepEqual(await ask(env, `GET /market?version=${version}`), [200, { version, online: [] }]);
  const [, { id }] = await sell(env, key, { item: 'Moai' });
  const [, newer] = await ask(env, `GET /market?version=${version}`);
  assert.ok(newer.version > version && newer.offers.length === 1);
  for (const way of ['market', 'prices?item=Moai']) assert.equal((await ask(env, `GET /${way}`, { key }))[0], 200); // with your key it's always new, see ask()
  await ask(env, `DELETE /market?id=${id}`, { key });
  const [, empty] = await ask(env, `GET /market?version=${newer.version}`);
  assert.ok(empty.version > newer.version && empty.offers.length === 0);
});

test('you can only sell what you have', async () => {
  const env = place();
  const key = await somebody(env);
  for (const [item, amount, status] of [['Moai', 4, 409], ['Moai', 2, 200], ['Moai', 2, 409], ['Moai', 1, 200], ['Moai', 1, 409], ['Red X', 1, 409], ['Leo Star Sign', 1, 200]]) {
    assert.equal((await sell(env, key, { item, amount }))[0], status, `${amount} ${item}`);
  }
  const empty = await logIn(env, OTHER); // never collected anything
  assert.deepEqual(await sell(env, empty, { item: 'Moai' }), [409, { error: 'gone' }]);
  assert.deepEqual(await sell(env, empty, { item: 'Kazoo', bee: [1, 1] }), [409, { error: 'gone' }]);
  assert.equal((await ask(env, 'POST /market', { body: { item: 'Moai', amount: 1, ...price(1) } }))[0], 401);
});

test('a price is Star Signs, items or both, and nothing else', async () => {
  const env = place();
  const key = await somebody(env);
  const wrong = [
    price(0), price(-1, ['Kazoo', 1]), price(1.5), price('3'), price(10_000), price(undefined, ['Kazoo', 1]), { signs: 1 }, { signs: 1, wants: 'Kazoo' },
    price(1, ['Something', 1]), price(1, ['Kazoo', 0]), price(1, ['Kazoo', 100]), price(1, ['Kazoo']), price(1, 'Kazoo'), price(1, ['Moai', 1], ['Moai', 1]),
    price(1, ['Moai', 1, {}]), price(1, ['Moai', 1, null]), price(1, ['Kazoo', 2, { Potential: '4/5' }]), price(1, ['Kazoo', 1, [1, 1]]), price(1, ['Kazoo', 1, 'good']),
    price(1, ['Kazoo', 1], ['Lei', 1], ['Beret', 1], ['Moai', 1], ['Red X', 1]), { ...price(1), item: '<b>Moai</b>' }, { ...price(1), item: 5 },
    { ...price(1), amount: 0 }, { ...price(1), amount: '1' }, { ...price(1), amount: 1000 }, { ...price(1), item: 'constructor' },
  ]; // prettier-ignore
  for (const one of wrong) assert.deepEqual(await sell(env, key, { item: 'Moai', signs: undefined, wants: undefined, ...one }), [400, { error: 'this is not an offer' }], JSON.stringify(one));
  for (const raw of ['', 'null', '[]', '{']) assert.equal((await ask(env, 'POST /market', { key, raw }))[0], 400);
  assert.equal((await offers(env)).length, 0);
  assert.equal((await sell(env, key, { item: 'Moai', ...price(0, ['Kazoo', 99]) }))[0], 200);
  assert.equal((await sell(env, key, { item: 'Moai', ...price(9999) }))[0], 200);
});

test('another price', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  const [, { id }] = await sell(env, key, { item: 'Moai', amount: 2 });
  await later(env, 5 * MINUTE);
  assert.deepEqual(await sell(env, key, { item: 'Moai', amount: 3, ...price(7, ['Lei', 1]), instead: id }), [200, { id }]);
  const [found] = await offers(env);
  assert.deepEqual([found.id, found.amount, found.signs, found.wants], [id, 3, 7, [['Lei', 1]]]);
  await later(env, 5 * MINUTE);
  for (const [who, more] of [[key, { amount: 4 }], [other, {}], [key, { item: 'Leo Star Sign' }], [key, { instead: 500 }]]) {
    assert.deepEqual(await sell(env, who, { item: 'Moai', instead: id, ...more }), [409, { error: 'gone' }]);
  }
  for (const instead of ['x', `${id}`, -1, 1.5, {}, [id], true]) {
    assert.deepEqual(await sell(env, key, { item: 'Moai', instead }), [400, { error: 'this is not an offer' }]);
  }
  assert.equal((await offers(env)).length, 1);
  for (const instead of ['', false]) assert.equal((await sell(env, other, { item: 'Cub Buddy Voucher', instead }))[0], 200); // then it's just a new one
});

test('a price stays for five minutes', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  const his = await open(env, other, '0.40');
  await looks(env, his, 1001);
  for (const [what, list] of [[{ item: 'Moai' }, 'offers'], [{ item: 'Red X', buying: true, ...price(1) }, 'wanted']]) {
    const [, { id }] = await sell(env, key, what);
    const change = (signs) => sell(env, key, { ...what, signs, wants: [], instead: id });
    const there = async () => (await ask(env, 'GET /market'))[1][list].find((one) => one.id === id);
    for (const signs of [1, 1]) {
      assert.deepEqual(await change(signs), [409, { error: 'too soon' }]);
      await later(env, 4 * MINUTE);
      const before = his.heard.length;
      assert.deepEqual(await change(signs), [409, { error: 'too soon' }]);
      assert.equal(his.heard.length, before); // that is nobody's business
      const { fixed } = await there();
      assert.ok(fixed > 57 && fixed <= 60, String(fixed));
      await later(env, fixed);
      assert.ok(!('fixed' in (await there())));
      assert.deepEqual(await change(signs), [200, { id }]); // also when it's the same one, and then it stays for five minutes again
      const news = his.heard.at(-1).market[list][0];
      assert.ok(news.id === id && news.signs === signs && news.fixed > 297);
    }
  }
});

test('unlisting it is no way around that', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  const [hers, his] = [await open(env, key, '0.40'), await open(env, other, '0.40')];
  await looks(env, his, 1001);
  const unlist = (id, who = key) => ask(env, `DELETE /market?id=${id}`, { key: who });
  const there = async () => (await offers(env)).map((one) => [one.seller, one.item, one.signs]);
  /** Puts it there again, and gives for how long that one waits. */
  const again = async (signs, what = { item: 'Moai' }, who = key) => {
    const [status, { id, left, why }] = await sell(env, who, { ...what, signs });
    assert.equal(status, 200);
    return { id, minutes: Math.round(left / MINUTE), why };
  };
  const [first, sign] = [await again(5), await again(1, { item: 'Leo Star Sign' })];
  assert.deepEqual([first.minutes, first.why, sign.minutes], [0, undefined, 0]);
  await later(env, 2 * MINUTE);
  await unlist(first.id, other); // that isn't his, so nothing happens
  assert.deepEqual(env.market.rows('unlisted'), []);
  await unlist(first.id);
  assert.deepEqual(env.market.rows('unlisted').map(({ person, thing }) => [person, thing]), [[4815, 'Moai']]);
  await once_a_day(env); // that only forgets the ones that don't have to wait anymore
  const { version } = (await ask(env, 'GET /market'))[1];
  const second = await again(6);
  assert.deepEqual([second.minutes, second.why], [3, 'unlisted']); // what is left of those five minutes
  assert.equal((await ask(env, 'GET /market'))[1].version, version); // so for everybody else there is nothing new yet
  await later(env, 1 * MINUTE);
  const third = await again(7); // she has more of them
  await unlist(third.id);
  await unlist(second.id);
  const last = await again(50);
  assert.deepEqual([last.minutes, last.why], [5, 'unlisted']); // of those two it's the one that had to stay the longest
  const { out } = hers.heard.at(-1).you;
  assert.deepEqual(out.map((one) => [one.id, one.signs, one.why, one.times, one.left > 297, one.fixed > 297]), [[last.id, 50, 'unlisted', 0, true, true]]);
  for (const [what, who] of [[{ item: 'Cub Buddy Voucher' }], [{ item: 'Moai' }, other], [{ item: 'Moai', buying: true }]]) {
    assert.equal((await again(1, what, who)).minutes, 0); // that is something else
  }
  const [before, now_there] = [his.heard.length, await there()];
  await later(env, 5 * MINUTE + 2);
  assert.deepEqual((await there()).filter((one) => !now_there.some((other) => String(other) === String(one))), [[4815, 'Moai', 50]]); // and then it's there by itself
  assert.ok(his.heard.slice(before).some(({ market }) => market?.offers?.some(({ id }) => id === last.id)));
  await unlist(last.id);
  assert.equal((await again(8)).minutes, 0); // that price was old enough
  await ask(env, 'PUT /mine', { key, body: mine({ book: {} }) }); // she doesn't have it anymore, and that isn't the same as unlisting it
  await ask(env, 'PUT /mine', { key, body: mine() });
  assert.deepEqual([(await there()).filter(([seller]) => seller === 4815), (await again(9)).minutes], [[], 0]);
  assert.equal(env.market.rows('unlisted').length, 1);
  await once_a_day(env);
  assert.deepEqual(env.market.rows('unlisted'), []);
});

test('only you can take it out', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  const [, { id }] = await sell(env, key, { item: 'Moai' });
  assert.deepEqual(await ask(env, `DELETE /market?id=${id}`, { key: other }), [200, {}]);
  assert.equal((await ask(env, `DELETE /market?id=${id}`))[0], 401);
  for (const wrong of ['', '?id=', '?id=x', '?id=-1', '?id=1.5']) assert.equal((await ask(env, `DELETE /market${wrong}`, { key }))[0], 400);
  assert.equal((await offers(env)).length, 1);
  await ask(env, `DELETE /market?id=${id}`, { key });
  assert.equal((await offers(env)).length, 0);
});

test('what you do not have anymore goes out by itself', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  for (const [item, more] of [['Moai', {}], ['Moai', {}], ['Moai', {}], ['Cub Buddy Voucher', { amount: 2 }], ['Warm Scarf', { bee: [4, 7] }], ['Kazoo', { bee: [1, 1] }]]) {
    assert.equal((await sell(env, key, { item, ...more }))[0], 200);
  }
  await sell(env, other, { item: 'Moai' });
  const left = async (things) => {
    await ask(env, 'PUT /mine', { key, body: mine(things) });
    return (await offers(env)).filter((one) => one.seller === 4815).map((one) => one.item).sort();
  };
  const all = ['Cub Buddy Voucher', 'Kazoo', 'Moai', 'Moai', 'Moai', 'Warm Scarf'];
  assert.deepEqual(await left({}), all);
  assert.deepEqual(await left({ book: null }), all); // it didn't get to the Sticker Book this time
  assert.deepEqual(await left({ hive: [] }), all);
  assert.deepEqual(await left({ hive: [{ ...KAZOO, Column: 3 }, { ...SCARF, Column: 2, Bee: 'Shy' }] }), all); // other bees wear them now
  assert.deepEqual(await left({ book: { ...BOOK, Moai: 1, 'Cub Buddy Voucher': 1 } }), ['Kazoo', 'Moai', 'Warm Scarf']);
  assert.deepEqual(await left({ hive: [KAZOO, { ...SCARF, Potential: '2/5' }] }), ['Kazoo', 'Moai']); // that is another scarf
  assert.equal((await offers(env)).filter((one) => one.seller === 99).length, 1);
});

test('a beequip that no bee wears', async () => {
  const env = place();
  const [scarf, kazoo] = [SCARF, KAZOO].map(({ Column, Row, Bee, Level, ...one }) => one);
  const key = await somebody(env, {}, mine({ hive: [KAZOO], case: [scarf], storage: [{ ...kazoo, Potential: '5/5' }, { ...scarf, Potential: '4/5' }] }));
  for (const [item, bee, stars] of [['Warm Scarf', [0, 1], '1/5'], ['Kazoo', [0, 2], '5/5'], ['Warm Scarf', [0, 3], '4/5'], ['Kazoo', [1, 1], '3/5']]) {
    assert.equal((await sell(env, key, { item, bee }))[0], 200);
    assert.equal((await offers(env))[0].about.Potential, stars);
  }
  for (const bee of [[0, 1], [0, 2], [0, 4], [0, 0], [-1, 1], [0, 1.5]]) assert.deepEqual(await sell(env, key, { item: 'Warm Scarf', bee }), [409, { error: 'gone' }]);
  assert.equal((await sell(env, key, { item: 'Red X', buying: true, ...price(0, ['Kazoo', 1, [0, 2]]) }))[0], 200); // and you can give it
  const left = async (things) => {
    await ask(env, 'PUT /mine', { key, body: mine(things) });
    return (await offers(env)).map((one) => `${one.item} ${one.about.Potential}`);
  };
  // a bee wears one of them now, and another one is in the Case
  const all = ['Kazoo 3/5', 'Warm Scarf 4/5', 'Kazoo 5/5', 'Warm Scarf 1/5'];
  assert.deepEqual(await left({ hive: [{ ...KAZOO, Potential: '5/5' }], case: [{ ...scarf, Potential: '4/5' }, kazoo], storage: [scarf] }), all);
  assert.deepEqual(await left({ hive: [], case: [kazoo] }), all); // it didn't get to your bees this time
  assert.deepEqual(await left({ hive: [KAZOO], case: [scarf], storage: [] }), ['Kazoo 3/5', 'Warm Scarf 1/5']);
  assert.deepEqual((await ask(env, 'GET /market'))[1].wanted, []); // what you gave for that is gone too
});

test('something that you want to buy', async () => {
  const env = place();
  const [key, zoe] = [await somebody(env, OTHER, mine({ book: { Moai: 1, 'Leo Star Sign': 15, 'Aries Star Sign': 5 } })), await somebody(env)];
  const want = (what) => sell(env, key, { buying: true, ...what });
  const [, { id }] = await want({ item: 'Red X', amount: 5, ...price(2, ['Moai', 1]) });
  const [status, { id: scarf }] = await want({ item: 'Warm Scarf', about: { Potential: '4/5' } });
  assert.deepEqual([status, (await want({ item: 'Kazoo' }))[0]], [200, 200]);
  const market = async () => (await ask(env, 'GET /market'))[1];
  assert.deepEqual((await market()).offers, []); // so an older app doesn't show it as something that is for sale
  const { age, fixed, ...first } = (await market()).wanted.at(-1);
  assert.ok(age < 3 && fixed > 297);
  assert.deepEqual(first, { id, item: 'Red X', about: null, amount: 5, signs: 2, wants: [['Moai', 1]], seller: 99, name: 'Bob', username: 'bob', rep: 0 });
  assert.deepEqual((await market()).wanted.map((one) => [one.item, one.about]), [['Kazoo', null], ['Warm Scarf', { Potential: '4/5' }], ['Red X', null]]);

  assert.deepEqual(await want({ item: 'Red X', amount: 1 }), [409, { error: 'already' }]); // once is enough
  const better = { Potential: '5/5', Modifiers: ['+30% Convert Amount'] };
  const [, { id: another }] = await want({ item: 'Warm Scarf', about: better }); // but that is another one
  await later(env, 5 * MINUTE);
  assert.deepEqual(await want({ item: 'Warm Scarf', about: better, instead: scarf }), [409, { error: 'already' }]);
  assert.deepEqual(await want({ item: 'Warm Scarf', about: { Potential: '5/5' }, ...price(20), instead: scarf }), [200, { id: scarf }]);
  const changed = (await market()).wanted.filter((one) => one.item === 'Warm Scarf');
  assert.deepEqual(changed.map((one) => [one.id, one.about, one.signs]), [[another, better, 2], [scarf, { Potential: '5/5' }, 20]]);
  assert.deepEqual(await want({ item: 'Red X', instead: scarf }), [409, { error: 'gone' }]);
  assert.deepEqual(await sell(env, zoe, { item: 'Red X', buying: true, ...price(1), instead: id }), [409, { error: 'gone' }]); // that isn't hers
  for (const wrong of [{ about: { Potential: '6/5' } }, { about: 'good' }, { about: { Modifiers: 5 } }, { about: { Modifiers: ['+1% hello'] } }, { amount: 2 }, price(0), { item: 'Something' }]) {
    assert.equal((await want({ item: 'Lei', ...wrong }))[0], 400, JSON.stringify(wrong));
  }

  // She sells a Moai and wants to have more of them. For the second one it only counts what she gives.
  assert.equal((await sell(env, zoe, { item: 'Moai', amount: 3 }))[0], 200);
  const [, { id: hers }] = await sell(env, zoe, { item: 'Moai', buying: true, amount: 50, ...price(1) });
  assert.deepEqual(await sell(env, zoe, { item: 'Moai', instead: hers }), [409, { error: 'gone' }]);
  await ask(env, 'PUT /mine', { key: zoe, body: mine({ book: { 'Leo Star Sign': 1 } }) });
  assert.deepEqual([(await market()).offers, (await market()).wanted[0].id], [[], hers]);
  await ask(env, `DELETE /market?id=${hers}`, { key: zoe });
  assert.equal((await market()).wanted.length, 4);
});

test('what you give has to be yours', async () => {
  const env = place();
  const things = { hive: [SCARF, KAZOO, { ...KAZOO, Column: 2, Potential: '5/5' }], book: { Moai: 3, 'Leo Star Sign': 2, 'Aries Star Sign': 1 } };
  const key = await somebody(env, {}, mine(things));
  const want = (what) => sell(env, key, { item: 'Red X', buying: true, ...what });
  const wanted = async () => (await ask(env, 'GET /market'))[1].wanted;
  const NO = [409, { error: 'gone' }];
  for (const one of [
    price(4), price(3, ['Leo Star Sign', 1]), price(0, ['Moai', 4]), price(0, ['Saturn', 1]), price(1, ['Beret', 1]), price(0, ['Kazoo', 3]), price(1, ['Kazoo', 1, [4, 7]]),
    price(0, ['Kazoo', 1, [1, 1]], ['Kazoo', 1, [1, 1]]),
  ]) assert.deepEqual(await want(one), NO, JSON.stringify(one)); // prettier-ignore
  await ask(env, 'PUT /mine', { key, body: mine({ ...things, hive: [{ ...KAZOO, Modifiers: ['+1% hello'] }, SCARF] }) }); // misread
  assert.deepEqual(await want(price(0, ['Kazoo', 1, [1, 1]])), [409, { error: 'unknown' }]);
  await ask(env, 'PUT /mine', { key, body: mine(things) });
  for (const one of [price(0, ['Kazoo', 1, { Potential: '3/5' }]), price(0, ['Kazoo', 1, [1]]), price(0, ['Moai', 1, [1, 1]]), price(0, ['Kazoo', 2, [1, 1]])]) {
    assert.equal((await want(one))[0], 400, JSON.stringify(one)); // of what you give it says who wears it
  }
  const [status, { id }] = await want(price(2, ['Leo Star Sign', 1], ['Kazoo', 1, [2, 1]], ['Moai', 2]));
  assert.equal(status, 200);
  const five = { ...ON_KAZOO, Potential: '5/5' };
  assert.deepEqual((await wanted())[0].wants, [['Leo Star Sign', 1], ['Kazoo', 1, five], ['Moai', 2]]); // and then everybody sees what is on that
  await later(env, 5 * MINUTE);
  assert.deepEqual(await want({ ...price(0, ['Kazoo', 1, [1, 1]], ['Kazoo', 1, [2, 1]]), instead: id }), [200, { id }]);
  assert.deepEqual((await wanted())[0].wants, [['Kazoo', 1, ON_KAZOO], ['Kazoo', 1, five]]);

  // What she doesn't have anymore goes out by itself.
  const left = async (more) => {
    await ask(env, 'PUT /mine', { key, body: mine({ ...things, ...more }) });
    return (await wanted()).map((one) => one.item);
  };
  await want({ item: 'Lei', ...price(3) });
  await want({ item: 'Beret', ...price(0, ['Moai', 3]) });
  const all = ['Beret', 'Lei', 'Red X'];
  assert.deepEqual(await left({}), all);
  assert.deepEqual([await left({ book: null }), await left({ hive: [] })], [all, all]); // it didn't get to those this time
  assert.deepEqual(await left({ hive: things.hive.map((bee) => ({ ...bee, Row: bee.Row + 1 })) }), all); // other bees wear them now
  assert.deepEqual(await left({ book: { ...things.book, 'Leo Star Sign': 1 } }), ['Beret', 'Red X']);
  assert.deepEqual(await left({ hive: [KAZOO, { ...KAZOO, Column: 2, Potential: '4/5' }] }), ['Beret']); // that is another Kazoo
  assert.deepEqual(await left({ book: {} }), []);
});

test('what a beequip needs to have', async () => {
  const env = place();
  const key = await somebody(env);
  const about = { Potential: '4/5', Modifiers: ['+20% Convert Ameunt', '+Ability: Melody'] };
  const right = { ...about, Modifiers: ['+20% Convert Amount', '+Ability: Melody'] };
  assert.equal((await sell(env, key, { item: 'Moai', ...price(1, ['Kazoo', 1, about], ['Kazoo', 1, {}], ['Lei', 1, { Potential: '0/5', Modifiers: [] }], ['Beret', 1, { Modifiers: [], Potential: '1/5' }]) }))[0], 200);
  assert.deepEqual((await offers(env))[0].wants, [['Kazoo', 1, right], ['Kazoo', 1], ['Lei', 1], ['Beret', 1, { Potential: '1/5' }]]);

  for (const [item, wish, on, good] of needs) {
    const said = answerWith({ hive: [{ ...KAZOO, Beequip: item, ...on }] }, { item, amount: 1, about: wish && JSON.stringify(wish) }, [1, 1]);
    assert.equal(said.why, good ? undefined : 'too few stars', JSON.stringify([item, wish, on]));
  }

  // The buyer chooses which ones they give. When they don't say that, it's the first one that is good enough.
  const bee = (Row, Potential) => ({ ...KAZOO, Row, Potential });
  const two = { hive: [bee(1, '1/5'), bee(2, '4/5'), bee(3, '5/5')], book: {} };
  const asked = { signs: 0, wants: [['Kazoo', 1, { Potential: '4/5' }], ['Kazoo', 1]] };
  const stars = (places) => paid(two, asked, places).wants?.map(([, , on]) => on.Potential[0]).join('');
  assert.deepEqual([stars(), stars([[1, 3], [1, 2]]), stars([[1, 1], [1, 2]]), stars([[1, 2], [1, 2]])], ['41', '54', undefined, undefined]);
  assert.deepEqual(paid({ hive: two.hive, book: null }, { signs: 1, wants: [] }), { why: 'gone' });
});

test('60 offers is enough for one person', async () => {
  const env = place();
  const key = await somebody(env, {}, mine({ book: { Moai: 100, 'Leo Star Sign': 2 } }));
  for (let i = 0; i < 60; i++) assert.equal((await sell(env, key, { item: 'Moai' }))[0], 200);
  assert.deepEqual(await sell(env, key, { item: 'Moai' }), [409, { error: 'too many' }]);
  assert.deepEqual(await sell(env, key, { item: 'Moai', buying: true }), [409, { error: 'too many' }]);
});

test('nobody can put their own words in the Market', async () => {
  const env = place();
  const key = await somebody(env, {}, mine({ hive: [{ ...SCARF, Potential: 'call me', WaxKinds: ['Soft Wax', 'x'], Modifiers: ['+26% Energy', '+1% hello'] }] }));
  assert.deepEqual(await sell(env, key, { item: 'Warm Scarf', bee: [4, 7] }), [409, { error: 'unknown' }]);
  await ask(env, 'PUT /mine', { key, body: mine({ hive: [{ ...SCARF, Bee: 'hello', Potential: 'call me', WaxKinds: ['Soft Wax', 'x'], BeequipColor: 'hello' }] }) });
  assert.equal((await sell(env, key, { item: 'Warm Scarf', bee: [4, 7] }))[0], 200);
  assert.deepEqual((await offers(env))[0].about, { Potential: '', Modifiers: SCARF.Modifiers, Waxes: 1, WaxKinds: ['Soft Wax'] });

  assert.equal(bonusOf('Warm Scarf', '+29% ConvertAmount (28+1)'), '+29% Convert Amount (28+1)');
  assert.equal(bonusOf('Toy Drum', '-14% Enengy'), '-14% Energy'); // a misread letter
  assert.equal(bonusOf('Elf Cap', '+13% Convert At Hive'), '+13% Convert Rate At Hive'); // the game writes it like that for one bee
  assert.equal(bonusOf('Elf Cap', '[Hive Bonus] +1.1% Convert Rate At Hive'), '[Hive Bonus] +1.1% Convert Rate At Hive');
  assert.equal(bonusOf('Festive Wreath', '[Hive Bonus] +14,000 Capacity'), '[Hive Bonus] +14,000 Capacity');
  assert.deepEqual(['+10% Energy', '-10% Energy', '10% Energy'].map((text) => bonusOf('Beesmas Top', text)), ['+10% Energy', '-10% Energy', '-10% Energy']); // wax can turn it around
  assert.equal(bonusOf('Toy Drum', '+26000000000000% Attack'), null);
  assert.equal(bonusOf('Bang Snap', '+Ability: Blue Bomb+'), '+Ability: Blue Bomb+');
  assert.equal(bonusOf('Bang Snap', '+Ability: Blue Bomb'), '+Ability: Blue Bomb');
  for (const text of ['', 'Energy', '+26% Energy and more', '+26% Attack Attack', 5, null, 'x'.repeat(500)]) assert.equal(bonusOf('Toy Drum', text), null);
  assert.equal(bonusOf('Something', '+26% Energy'), null);
});

test('your new name, and two weeks away', async () => {
  const env = place();
  const [key, other] = [await somebody(env), await somebody(env, OTHER)];
  await sell(env, key, { item: 'Moai' });
  await sell(env, other, { item: 'Moai' });
  const { version } = (await ask(env, 'GET /market'))[1];
  for (const again of [false, true]) {
    await logIn(env, { name: 'Zed' });
    assert.equal((await ask(env, 'GET /market'))[1].version, version + 1, `${again}`); // the same name again is nothing new
  }
  assert.deepEqual((await offers(env)).map((one) => one.name), ['Bob', 'Zed']);
  const away = (days) => {
    env.USERDATA.sqlite.exec(`UPDATE logins SET used = ${now() - days * DAY}`);
    env.market.sqlite.exec(`UPDATE sellers SET seen = ${now() - days * DAY}`);
  };
  away(10);
  await once_a_day(env);
  assert.equal((await offers(env)).length, 2);
  away(15);
  await ask(env, 'GET /mine', { key }); // one of them is back
  await once_a_day(env);
  assert.deepEqual((await offers(env)).map((one) => one.name), ['Zed']);
  assert.deepEqual(env.market.rows('sellers').map((one) => one.name), ['Zed']); // and Bob's name is gone too
  assert.equal((await sell(env, await logIn(env, OTHER), { item: 'Moai' }))[0], 200); // until he comes back
});

test('its tables are only made once', async () => {
  const env = place();
  await sell(env, await somebody(env), { item: 'Moai' });
  const before = env.market.asked.length;
  new Switchboard(env.board.state, env); // it slept for a while, or there is new code
  assert.equal(env.market.asked.length - before, 2);
  assert.deepEqual([env.market.rows('offers').length, env.market.rows('steps')], [1, [{ step: 1 }, { step: 2 }]]);

  // When there is a problem halfway, none of them is there. So the next time it starts all over.
  const state = new Lines();
  const { sql } = state.storage;
  sql.exec = (words, ...values) => (/INTO steps/.test(words) ? assert.fail('there is a problem') : Object.getPrototypeOf(sql).exec.call(sql, words, ...values));
  assert.throws(() => new Switchboard(state, env), /there is a problem/);
  assert.deepEqual(sql.rows("sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite%'"), []);
  delete sql.exec;
  new Switchboard(state, env);
  assert.deepEqual([sql.rows('offers'), sql.rows('changed')], [[], [{ version: 1_000_000, offer: 0 }]]);
});

test('when the Market has a problem, the rest still works', async (t) => {
  t.mock.method(console, 'error', () => {});
  const env = place();
  env.market.exec = () => assert.fail('no database');
  const key = await somebody(env);
  assert.deepEqual((await ask(env, 'GET /mine?after=9999999999', { key }))[0], 200);
  assert.deepEqual(await ask(env, 'GET /market'), [500, { error: 'something went wrong' }]);
  delete env.market.exec;
  env.MARKET_RATE_LIMIT = { limit: async () => ({ success: false }) };
  assert.equal((await ask(env, 'GET /market'))[0], 200); // without an address nobody is counted
});
