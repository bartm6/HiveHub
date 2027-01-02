/*
 * What items are worth, in Star Signs. Every trade that is done tells something about that: the Star Signs that somebody paid, and
 * the other items in the price for what those are worth at that moment. So the more people trade, the better it knows.
 *
 * What an item is worth now is in the table worth, and what somebody really paid is in their trade.
 */
import { now } from './logins.js';
import { isSign, starsIn } from './market.js';
import { IN } from './talk.js';

const SOLD = 500; // trades in a graph, the newest ones
const COUNTS = 0.2; // so much a new trade counts for what an item is worth. Of the first ones all of them count the same

/** Where to look what this is worth. More stars make another price, so of a beequip it's the ones with as many stars first. */
const keysOf = (item, about) => (about ? [`${item} ${starsIn(about)}`, item] : [item]);

/** What is known about these things in a price. */
function worthsOf(market, wants) {
  const keys = wants.filter(([name]) => !isSign(name)).flatMap(([name, , about]) => keysOf(name, about));
  if (!keys.length) return new Map();
  return new Map(market.ask(`SELECT item, signs FROM worth WHERE item ${IN('?1')}`, JSON.stringify(keys)).map(({ item, signs }) => [item, signs]));
}

/** How many Star Signs one of this is, or undefined when it was never sold. */
const each = ([name, , about], known) => (isSign(name) ? 1 : keysOf(name, about).map((key) => known.get(key)).find((one) => one !== undefined));

/** How many Star Signs this price is, or null when something in it was never sold. */
function worthOf({ signs, wants }, known) {
  return wants.every((one) => each(one, known) !== undefined) ? wants.reduce((sum, one) => sum + one[1] * each(one, known), signs) : null;
}

/** This trade is done, so now it's known better what such an item is worth. Gives what this one was, or null when nobody knows that. A
 * problem with this is no reason to stop a trade. */
export function counted(market, trade) {
  try {
    const wants = JSON.parse(trade.wants);
    const worth = worthOf({ signs: trade.signs, wants }, worthsOf(market, wants));
    for (const key of worth === null ? [] : keysOf(trade.item, JSON.parse(trade.about))) {
      market.ask(
        `INSERT INTO worth (item, signs, trades) VALUES (?1, ?2, 1)
           ON CONFLICT (item) DO UPDATE SET trades = trades + 1, signs = signs + (?2 - signs) * MAX(${COUNTS}, 1.0 / (trades + 1))`,
        key,
        worth / trade.amount,
      );
    }
    return worth;
  } catch (problem) {
    console.error(problem);
    return null;
  }
}

/** GET /prices?item=Moai. Every trade of it that is done, the oldest one first: [seconds ago, how many, how many stars, what the
 * price was worth, the Star Signs in it, and the other items]. When nobody knows yet what those are worth it's not there, and then
 * they are in `unknown`. */
export function prices(market, item) {
  const found = market.ask(
    `SELECT ?2 - changed AS age, amount, signs, wants, about, worth FROM trades WHERE item = ?1 AND state = 'done' ORDER BY id DESC LIMIT ${SOLD}`,
    item,
    now(),
  );
  const trades = found.map((one) => ({ ...one, about: JSON.parse(one.about), wants: JSON.parse(one.wants) }));
  // When they traded, nobody knew what something in it was worth. By now that can be different.
  const known = worthsOf(market, trades.flatMap(({ worth, wants }) => (worth === null ? wants : [])));
  for (const one of trades) one.worth ??= worthOf(one, known);
  const sold = trades
    .filter(({ worth }) => worth !== null)
    .map(({ age, amount, about, worth, signs, wants }) => [age, amount, starsIn(about), Math.round(worth * 100) / 100, signs, wants.map(([name, many]) => [name, many])]);
  const last = trades.find(({ worth }) => worth === null)?.wants.filter((one) => each(one, known) === undefined) ?? [];
  return { sold: sold.reverse(), unknown: [...new Set(last.map(([name]) => name))] };
}
