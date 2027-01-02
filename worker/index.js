/*
 * The part of HiveHub that runs on Cloudflare. hivehub/cloud.py in the app asks it these things:
 *
 *   POST   /login    {token}                    What Roblox says about you (worker/roblox.js). Gives {key}
 *   POST   /logout                              The key doesn't work anymore
 *   GET    /mine?after=1798570000               What you collected the last time
 *   PUT    /mine     {age, hive, book ...}      What you collected just now, or `age` seconds ago
 *   GET    /market?after=1012                   What everybody sells and wants, as far as that is different since version 1012
 *   POST   /market   {item, amount, signs ...}  Sell or want something, or change that (worker/market.js). Gives {id, left}
 *   POST   /market   {again}                    Something of yours that is out comes back in the Market
 *   DELETE /market?id=12                        Unlist it
 *   GET    /prices?item=Moai                    What people really paid for something (worker/prices.js)
 *   POST   /trades   {offer, signs, wants ...}  You buy or sell that, for this price (worker/trades.js). Gives {id}
 *   POST   /trades   {trade, say, server}       Say yes, no, join, again, meet, here, done, not done, stop or seen. Gives {server}
 *   POST   /trades   {say}                      Say that you're away or back
 *   GET    /account?after=1798570000            Since when you are here, and what you sold and bought after that moment
 *   GET    /line?version=0.39                   A line over which the app hears everything that is new (worker/switchboard.js)
 *   POST   /newest   {version}                  GitHub published this version of the app (worker/updates.js)
 *
 * Everybody can log in and look at the Market. The rest needs that key: "Authorization: Bearer <key>". The answer to both ways
 * of /mine is {collected, mine}: when the newest of what you collected is from, and that itself when the app doesn't have it yet.
 * That is {hive, book, stack, case, storage, buffs, items, vouchers, badges, stats}: your bees, your Sticker Book and Sticker Stack, the
 * beequips that no bee wears, and what is in the tab Equipment.
 *
 * Who you are and what you collected is in the database hivehub-userdata. The Market is in the switchboard. So this looks up who asks it and
 * what they have, and the switchboard does the rest in one go.
 *
 * People can have an older app for a while. So this always has to work with those too.
 */
import { forgetOldLogins, forgetOldThings, logIn, logOut, now, personOf } from './logins.js';
import { isItem } from './market.js';
import { whoIs } from './roblox.js';
import { answer, askMarket, isObject, no, sent, switchboard, tooOften } from './talk.js';
import { published } from './updates.js';

export { Switchboard } from './switchboard.js';

const LONG_AGO = 10 * 365 * 24 * 3600;
const [MARKET, PRICES] = [10, 60]; // so many seconds everybody gets the same answer
const PLACES = ['case', 'storage']; // where the beequips are that no bee wears. Apps before 0.28 don't know those
const ABOUT_YOU = ['items', 'vouchers', 'badges', 'stats']; // what you wear and so on, as lists of texts and numbers. Apps before 0.41 don't know those
/** Something extra. When that has a problem, the rest goes on. */
const extra = (what) => what.catch((problem) => console.error(problem));

async function login(request, env) {
  const person = await whoIs((await sent(request))?.token);
  if (person.wrong) {
    console.warn(`Somebody couldn't log in: ${person.wrong}`);
    return no(403, person.wrong);
  }
  const key = await logIn(env, person);
  await extra(askMarket(env, 'here', { person: person.id, names: { username: person.username, name: person.name } }));
  return answer({ key });
}

/** Asks for the newest that this person has, when the app has something older. `has` is what the app has, when that is known. */
const newestOf = (env, person, after, has = null) =>
  env.USERDATA.prepare('SELECT collected, CASE WHEN collected > ?2 AND mine IS NOT ?3 THEN mine END AS mine FROM people WHERE id = ?1').bind(person, after, has);
/** And gives that. `mine` is already JSON. */
const newest = ({ collected, mine }) => answer(`{"collected":${collected ?? 0}${mine ? `,"mine":${mine}` : ''}}`);

async function give(request, env, person, { collected }) {
  const after = Number(new URL(request.url).searchParams.get('after')) || 0;
  return newest(collected > after ? await newestOf(env, person, after).first() : { collected });
}

/** The same things always become the same text, in whatever order they were read. */
const inOrder = (one) => {
  if (Array.isArray(one)) return one.map(inOrder);
  return isObject(one) ? Object.fromEntries(Object.keys(one).sort().map((name) => [name, inOrder(one[name])])) : one;
};

const isRow = (one) => Array.isArray(one) && one.length <= 40 && one.every((part) => ['string', 'number'].includes(typeof part));

/** Writing costs a thousand times as much as reading. So when it's the same as what is there already, nothing is written. */
async function take(request, env, person) {
  const letter = await sent(request);
  const right =
    letter &&
    Number.isFinite(letter.age) &&
    Array.isArray(letter.hive) &&
    letter.hive.length <= 50 &&
    letter.hive.every(isObject) &&
    [letter.book, letter.stack].every((one) => one === null || isObject(one)) &&
    PLACES.every((name) => letter[name] == null || (Array.isArray(letter[name]) && letter[name].length <= 250 && letter[name].every(isObject))) &&
    ABOUT_YOU.every((name) => letter[name] == null || (Array.isArray(letter[name]) && letter[name].length <= 250 && letter[name].every(isRow))) &&
    (letter.buffs == null || (isObject(letter.buffs) && isRow(Object.values(letter.buffs))));
  if (!right) return no(400, 'this is not a hive');
  // The clock of a computer can be wrong, so the app says how long ago it was.
  const collected = now() - Math.round(Math.min(Math.max(letter.age, 0), LONG_AGO));
  const hive = letter.hive.toSorted((one, other) => one.Column - other.Column || one.Row - other.Row);
  const kept = Object.fromEntries([...PLACES, 'buffs', ...ABOUT_YOU].filter((name) => letter[name]).map((name) => [name, letter[name]]));
  const mine = JSON.stringify(inOrder({ hive, book: letter.book, stack: letter.stack, ...kept }));
  const save = env.USERDATA.prepare('UPDATE people SET collected = ?2, mine = ?3 WHERE id = ?1 AND (collected IS NULL OR collected <= ?2) AND mine IS NOT ?3');
  const [{ meta }, { results }] = await env.USERDATA.batch([save.bind(person, collected, mine), newestOf(env, person, 0, mine)]);
  if (!meta.changes) return newest(results[0]); // it's the same, or another computer has something newer
  const { book, case: in_case, storage } = letter;
  await extra(askMarket(env, 'collected', { person, mine: { hive, book, case: in_case, storage } }));
  return answer({ collected });
}

/** Everybody can look in the Market, also without logging in. Apps before 0.38 say `version` in place of `after`, and those get everything
 * when something changed. */
async function look(request, env) {
  const said = new URL(request.url).searchParams;
  const whole = said.has('after') ? undefined : true;
  const found = await askMarket(env, 'look', { after: Number(said.get(whole ? 'version' : 'after')) || 0, whole });
  return answer(await found.text(), 200, lasts(request, MARKET));
}

async function prices(request, env) {
  const item = new URL(request.url).searchParams.get('item');
  if (!isItem(item)) return no(400, 'this is not an item');
  const found = await askMarket(env, 'prices', { item });
  return answer(await found.text(), 200, lasts(request, PRICES));
}

/** After something of your own the app asks those two with its key, although everybody can ask them. Then it gets a new answer. */
const lasts = (request, seconds) => (request.headers.has('Authorization') ? 0 : seconds);

/** Somebody does something in the Market. What they have goes with it when that matters: for something new, or to answer somebody. */
const inMarket = (what) => async (request, env, person, { username, name, mine }) => {
  const letter = (await sent(request)) ?? {};
  const me = 'item' in letter || 'offer' in letter ? { username, name, mine } : null;
  return askMarket(env, what, { person, me, letter });
};
const WHAT_THEY_HAVE = ['username', 'name', 'mine'];

async function without(request, env, person) {
  const id = Number(new URL(request.url).searchParams.get('id'));
  return Number.isSafeInteger(id) && id > 0 ? askMarket(env, 'without', { person, id }) : no(400, 'this is not an offer');
}

/** What is in the tab Account: {since, trades, done}. Who has most of it already says `after`, and then it's only what is new. */
async function account(request, env, person, { since }) {
  const after = Number(new URL(request.url).searchParams.get('after')) || 0;
  const past = await askMarket(env, 'account', { person, after });
  return answer({ since, ...(await past.json()) });
}

async function line(request, env, person, { collected }) {
  if (request.headers.get('Upgrade') !== 'websocket') return no(426, 'this is only for a line');
  const said = new URL(request.url).searchParams;
  const about = new URLSearchParams({ person, collected: collected ?? 0, version: said.get('version') ?? '', market: said.get('market') ?? '' });
  return switchboard(env, `/line?${about}`, request);
}

async function logout(request, env) {
  await logOut(request, env);
  return answer({});
}

/** Also for who has no key, so this counts by where they are on the internet. */
const forEverybody = (limit, what) => async (request, env) => {
  if (await tooOften(env[limit], request.headers.get('CF-Connecting-IP'))) return no(429, 'too often');
  return what(request, env);
};

/** Only for who shows a key that works. What else it has to know about them, is `more`. */
const withKey = (what, more) => async (request, env) => {
  const me = await personOf(request, env, (somebody) => extra(askMarket(env, 'here', { person: somebody })), more);
  if (me === null) return no(401, 'log in again');
  if (await tooOften(env.MINE_RATE_LIMIT, me.id)) return no(429, 'too often');
  return what(request, env, me.id, me);
};

const WAYS = {
  'GET /': async () => answer({ hello: 'This is HiveHub.' }),
  'POST /login': forEverybody('LOGIN_RATE_LIMIT', login),
  'POST /logout': logout,
  'GET /mine': withKey(give),
  'PUT /mine': withKey(take),
  'GET /market': forEverybody('MARKET_RATE_LIMIT', look),
  'POST /market': withKey(inMarket('offer'), WHAT_THEY_HAVE),
  'DELETE /market': withKey(without),
  'GET /prices': forEverybody('MARKET_RATE_LIMIT', prices),
  'POST /trades': withKey(inMarket('trade'), WHAT_THEY_HAVE),
  'GET /account': withKey(account),
  'GET /line': withKey(line),
  'POST /newest': forEverybody('LOGIN_RATE_LIMIT', published),
};

export default {
  async fetch(request, env) {
    const what = WAYS[`${request.method} ${new URL(request.url).pathname}`];
    if (!what) return no(404, 'there is nothing here');
    try {
      return await what(request, env);
    } catch (problem) {
      console.error(problem);
      return no(500, 'something went wrong');
    }
  },
  /** Once a day, see wrangler.jsonc. */
  async scheduled(_, env) {
    await extra(forgetOldLogins(env).then(() => forgetOldThings(env)));
    await askMarket(env, 'daily');
  },
};
