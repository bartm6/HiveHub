/*
 * The rules of the Market, so that a price is real: who asks 5 Star Signs for something, has to sell it for that. Cloudflare
 * decides all of this by its own clock. The apps only show it, and say what people click.
 *
 *   - Somebody gives what you ask. From when you both have HiveHub open, you have 5 minutes to say yes.
 *   - After a yes you both have 15 minutes to trade, from when you both can click Join. You can try that as often as you want.
 *   - You say no, you are too late or you don't come: it's out of the Market for 15 minutes, and then it's back by itself.
 *   - Three times in a row with the same thing: it's out until you list it again, and you get a warning.
 *   - Five warnings in a month: you can't use the Market for a month.
 *   - Who answers a listing and then doesn't come, can't ask anybody for 15 minutes. The third time in a row that is a day, and
 *     a warning too.
 *   - After you set a price you can't change it for 5 minutes. You can unlist it, but a new listing of the same thing waits until those
 *     are over.
 *
 * Why you can't get around that, and why nobody can use it against somebody else:
 *
 *   - Closing HiveHub, unlisting it or changing the price doesn't help. The clock goes on, and what went wrong is about all of your
 *     listings of the same thing, also about a new one.
 *   - A no to your own price always counts, also when the other one isn't there at that moment. And so does a yes that you stop.
 *   - Who misses something is away until they click something in HiveHub, and nothing has to be done in time by who is away. So
 *     somebody who sleeps while the game is open only gets it once.
 *   - When they both clicked Join and it still didn't work, nobody knows by who that was. It counts for both of them then, but
 *     warnings that are all about the same one or two people never close the Market for somebody.
 *   - Two people who failed twice on one day can't try it again until the next day.
 *   - They both have to say that a trade is done. Who doesn't answer that within 5 minutes, agrees.
 *   - "In a row" ends with a trade that is done, but only once a month with the same person. Otherwise a second account is enough.
 *
 * What went wrong is in the table faults, see worker/tables.js.
 */
import { DAY, now } from './logins.js';
import { FIXED, MONTH, OUT, THING, different, thingOf, unlist } from './market.js';
import { IN } from './talk.js';

/** Seconds: to say yes or no, to click Join, and for the whole trade after a yes. */
export const [ANSWER, TOGETHER, TRADE] = [5 * 60, 2 * 60, 15 * 60];
const [ROW, WARNINGS, PEOPLE] = [3, 5, 3]; // times in a row, warnings in a month, and with so many different people at least
const TWICE = 2; // so often two people can fail on one day
/** What is in `fault` when it isn't one person. */
export const [NOBODY_KNOWS, BOTH] = [0, -1];

const SAME = 'person = ?1 AND thing IS ?2';
/** How many warnings somebody has. ?2 is the time. */
const warningsOf = (who) => `(SELECT COUNT(*) FROM faults WHERE person = ${who} AND id = warning AND at > ?2 - ${MONTH})`;
/** Until when somebody can't ask anybody. */
const waitsOf = (who) =>
  `(SELECT MAX(at + CASE WHEN id = warning THEN ${DAY} WHEN sure THEN ${OUT} ELSE 0 END) FROM faults WHERE person = ${who} AND thing IS NULL)`;

/** Something went wrong by this person. Gives whether that is a warning, and whether the Market is closed for them now. */
function count(market, person, other, thing, { state, fault }, out) {
  const time = now();
  const sure = fault !== NOBODY_KNOWS && state !== 'late'; // who was late can be asleep
  const { id } = market.one(
    'INSERT INTO faults (person, thing, other, why, at, sure) VALUES (?1, ?2, ?3, ?4, ?5, ?6) RETURNING id',
    person,
    thing,
    other,
    state,
    time,
    sure ? 1 : 0,
  );
  const warning = market.one(`SELECT COUNT(*) AS times FROM faults WHERE ${SAME} AND warning IS NULL`, person, thing).times >= ROW;
  if (warning) market.ask(`UPDATE faults SET warning = ?3 WHERE ${SAME} AND warning IS NULL`, person, thing, id);
  if (thing !== null && (out || warning)) {
    const which = `seller = ?1 AND ${THING('buying')} = ?2 AND shows IS NOT NULL`;
    different(market, which, person, thing);
    market.ask(`UPDATE offers SET why = ?3, shows = ?4 WHERE ${which}`, person, thing, state, warning ? null : time + OUT);
  }
  return { person, thing, warning, locked: warning && lock(market, person, time) };
}

/** Closes the Market for somebody with too many warnings. */
function lock(market, person, time) {
  const locked = market.one(
    `UPDATE sellers SET locked = ?3 WHERE id = ?1 AND ${warningsOf('?1')} >= ${WARNINGS}
       AND (SELECT COUNT(DISTINCT CASE WHEN sure THEN -id ELSE other END) FROM faults WHERE person = ?1 AND warning IS NOT NULL) >= ${PEOPLE} RETURNING id`,
    person,
    time,
    time + MONTH,
  );
  if (!locked) return false;
  unlist(market, 'seller = ?1', person, 'lock');
  market.ask('DELETE FROM faults WHERE person = ?1', person); // after that they start with a clean sheet
  return true;
}

/** This trade went wrong, and `fault` says by who. Their listing goes out for a while, but not without `out`: that is when the other
 * one didn't want it anymore. Gives what that means for each of them, see count(). */
export function blame(market, one, out) {
  const [owner, asker] = one.by_seller ? [one.buyer, one.seller] : [one.seller, one.buyer];
  const by = (person) => [person, NOBODY_KNOWS, BOTH].includes(one.fault);
  const found = [];
  if (by(owner)) found.push(count(market, owner, asker, thingOf(one.by_seller, one.item, one.about), one, out));
  if (by(asker)) found.push(count(market, asker, owner, null, one));
  return found;
}

/** This trade is done, so what goes wrong after it isn't in a row with what was before. */
export function wentWell(market, { id, by_seller, seller, buyer, item, about }) {
  const [owner, asker] = by_seller ? [buyer, seller] : [seller, buyer];
  market.ask(
    `DELETE FROM faults WHERE warning IS NULL AND ((person = ?1 AND thing = ?2) OR (person = ?3 AND thing IS NULL)) AND NOT EXISTS
       (SELECT 1 FROM trades WHERE state = 'done' AND id <> ?4 AND seller IN (?1, ?3) AND buyer IN (?1, ?3) AND changed > ?5)`,
    owner,
    thingOf(by_seller, item, about),
    asker,
    id,
    now() - MONTH,
  );
}

/** Why somebody can't ask this other one something now, or nothing when they can. */
export function whyNot(market, person, other) {
  const time = now();
  const { locked, waits, often } = market.one(
    `SELECT (SELECT locked FROM sellers WHERE id = ?1) AS locked, ${waitsOf('?1')} AS waits,
            (SELECT COUNT(*) FROM faults WHERE person = ?1 AND thing IS NULL AND other = ?2 AND at > ?3) AS often`,
    person,
    other,
    time - DAY,
  );
  if (locked > time) return 'locked';
  if (waits > time) return 'wait';
  return often >= TWICE ? 'twice' : undefined;
}

/** How these people stand in the Market: whether they have something there (listed) and whether they are away. And under `you` what to say
 * to them about it: how many warnings they have (without the ones that are too many, but only about one or two people), for how long they
 * can't ask anybody (wait) or can't do anything (locked), how often in a row they didn't come when they asked somebody (missed), which
 * listings of their own are in the Market now (offers) and which ones are out. Of those, `left` is when it's back, and `times` is how often
 * in a row it went wrong. And `fixed` is for how long its price stays. It's a Map by their numbers, without who never was in the Market. */
export function standingOf(market, people) {
  const found = market.ask(
    `SELECT id, away, MAX(locked - ?2, 0) AS locked, MAX(COALESCE(${waitsOf('sellers.id')}, 0) - ?2, 0) AS wait,
            MIN(${warningsOf('sellers.id')}, ${WARNINGS - 1}) AS warnings,
            (SELECT COUNT(*) FROM faults WHERE person = sellers.id AND thing IS NULL AND warning IS NULL) AS missed,
            (SELECT json_group_array(json_object('id', offers.id, 'item', item, 'about', json(about), 'amount', amount, 'signs', signs, 'wants', json(wants),
                      'buying', buying, 'seller', seller, 'name', name, 'username', username, 'rep', rep, 'age', ?2 - since, 'left', shows - ?2, 'why', why,
                      'fixed', ${FIXED}, 'times', (SELECT COUNT(*) FROM faults WHERE person = seller AND thing = ${THING('buying')} AND warning IS NULL)))
               FROM offers WHERE seller = sellers.id) AS theirs
       FROM sellers WHERE id ${IN('?1')}`,
    JSON.stringify(people),
    now(),
  );
  const read = ({ id, theirs, ...me }) => {
    const all = JSON.parse(theirs).sort((one, other) => other.id - one.id); // the newest first
    const isOut = ({ left }) => left === null || left > 0;
    const offers = all.filter((one) => !isOut(one)).map(({ left, why, times, ...one }) => one);
    return [id, { listed: offers.length > 0, away: Boolean(me.away), you: { ...me, away: Boolean(me.away), offers, out: all.filter(isOut) } }];
  };
  return new Map(found.map(read));
}

/** After a month nothing of this counts anymore. */
export const forgetOldFaults = (market) => market.ask('DELETE FROM faults WHERE at < ?1', now() - MONTH);
