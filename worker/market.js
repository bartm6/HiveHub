/*
 * The Market: what people want to sell and what they want to buy. You can only sell what you have, and only give what you have, going by
 * what Inspect hive found the last time. What you don't have anymore the next time goes away by itself, and so does everything of somebody
 * who didn't use HiveHub for two weeks. What nobody wanted for a month is out until you list it again, and so is something that you don't
 * want to trade for your own price (worker/rules.js). And a price that you set stays for 5 minutes, because everybody has to hear it when
 * it's another one.
 *
 * All of this happens in the switchboard, one thing after the other. What is there, and where `market` comes from, is in worker/tables.js.
 *
 * A price is a number of Star Signs and a few items, such as [["Moai", 2], ["Kazoo", 1, {Potential, Modifiers}]]. What it says
 * about a beequip is what is on it. Or what it needs to have at least, when it's one that somebody wants.
 *
 * The names of all items come from the same lists as in the app, and a bonus is written again with the words of those lists. So
 * nobody can put a text of their own in the Market.
 */
import beequips from '../hivehub/beequips.json' with { type: 'json' };
import stickers from '../hivehub/stickers.json' with { type: 'json' };
import { DAY, now } from './logins.js';
import { IN, answer, isObject, no } from './talk.js';

const MOST = 60; // listings of one person
const ITEMS = 4; // different ones in a price
const SHOWN = 1000; // of all listings, the newest ones
const KEPT = 1000; // changes of the Market. Who has something older than those gets everything
const LASTS = 14 * DAY;
export const MONTH = 30 * DAY;
export const OUT = 15 * 60; // so many seconds something is out when a trade of it went wrong
const STAYS = 5 * 60; // and so many seconds a price stays
/** For in the database: how many of those are left, when ?2 is the time. */
export const FIXED = `MAX(priced + ${STAYS} - ?2, 0)`;
const WAXES = new Set(['Soft Wax', 'Hard Wax', 'Swirled Wax', 'Caustic Wax'].flatMap((wax) => [wax, `${wax}, failed`]));

const AMOUNT = /\d[\d,]*(?:\.\d+)?/;
const STICKERS = new Set(stickers.map((one) => one.name));
export const isSign = (name) => name.endsWith(' Star Sign');
/** A bonus without its amount, to compare two of them. The game writes "(28+1)" behind one with wax on it, and for one bee it
 * writes "Attack" and "Convert At Hive". The app does the same: without_amount() in facts.py. */
const letters = (text) => {
  const all = text.replace(/\([^a-z]*\)$/, '').replaceAll(/[+-]?\d[\d,]*(?:\.\d+)?/g, '').replaceAll(' ', '').toLowerCase();
  return all.replace('beeattack', 'attack').replace('convertathive', 'convertrateathive');
};
const BONUSES = new Map(
  beequips.map((one) => {
    const texts = one.bonuses.flatMap((bonus) => bonus.one_of?.map((ability) => `+Ability: ${ability}`) ?? [bonus.text]);
    return [one.name, new Map(texts.map((text) => [letters(text.replace('{}', '1')), text]))];
  }),
);
/** The bonuses that are better when they are lower. Wax never makes something worse. */
const LOWER = new Set(beequips.flatMap((one) => one.bonuses.filter(({ wax }) => wax?.[0] < 0).map(({ text }) => letters(text.replace('{}', '1')))));
export const isItem = (name) => STICKERS.has(name) || BONUSES.has(name);
const isCount = (number, most, least = 1) => Number.isInteger(number) && number >= least && number <= most;
/** Where a beequip is: the [column, row] of who wears it, or [0, number] when no bee does. */
export const isPlace = (one) => Array.isArray(one) && one.length === 2 && isCount(one[0], 50, 0) && isCount(one[1], 500);

/** How many letters are different, up to 3. */
function apart(one, other) {
  if (Math.abs(one.length - other.length) > 2) return 3;
  let above = Array.from({ length: other.length + 1 }, (_, i) => i);
  for (let i = 1; i <= one.length; i++) {
    const row = [i];
    for (let j = 1; j <= other.length; j++) row.push(Math.min(row[j - 1] + 1, above[j] + 1, above[j - 1] + (one[i - 1] !== other[j - 1])));
    above = row;
  }
  return Math.min(3, above.at(-1));
}

/** The same bonus in the words of the list, or null when this beequip can't have it. The app can misread a letter or two. */
export function bonusOf(beequip, text) {
  const known = BONUSES.get(beequip);
  if (!known || typeof text !== 'string' || text.length > 120) return null;
  const said = letters(text);
  const near = [...known.keys()].map((one) => [apart(one, said), one]).sort((a, b) => a[0] - b[0])[0];
  if (!near || near[0] > 2 || near[0] * 6 > said.length) return null;
  const right = known.get(near[1]);
  if (!right.includes('{}')) return right;
  const amount = AMOUNT.exec(text);
  if (!amount || amount[0].length > 9) return null;
  const sign = text[amount.index - 1];
  const wax = /\((\d[\d,.]{0,8})\+(\d[\d,.]{0,8})\)$/.exec(text);
  return right.replace(/([+-]?)\{\}/, (_, usual) => (usual && '+-'.includes(sign) ? sign : usual) + amount[0]) + (wax ? ` ${wax[0]}` : '');
}

/** What a beequip needs to have, in the words of the lists: {Potential, Modifiers}, or null when any one is fine. Gives undefined
 * when that isn't something that it can have. */
function wishOf(beequip, about) {
  if (about === null) return null;
  const { Potential = '0/5', Modifiers = [] } = isObject(about) ? about : { Potential: 'wrong' };
  if (!/^[0-5]\/5$/.test(Potential) || !Array.isArray(Modifiers) || Modifiers.length > 20) return undefined;
  const bonuses = Modifiers.map((text) => bonusOf(beequip, text));
  if (bonuses.includes(null) || new Set(bonuses.map(letters)).size < bonuses.length) return undefined;
  if (Potential === '0/5' && !bonuses.length) return null;
  return { ...(Potential !== '0/5' && { Potential }), ...(bonuses.length && { Modifiers: bonuses }) };
}

export const starsIn = (about) => Number(about?.Potential?.[0] ?? 0);
/** The amount of a bonus, below 0 with a minus. An ability has none. */
function amountIn(text) {
  const amount = AMOUNT.exec(text);
  return amount && Number(amount[0].replaceAll(',', '')) * (text[amount.index - 1] === '-' ? -1 : 1);
}
/** Whether a beequip with this on it is what somebody wants. The app looks at that in the same way: Beequip.meets() in facts.py. */
function meets(wish, about) {
  const has = new Map(about.Modifiers.map((text) => [letters(text), amountIn(text)]));
  return (
    starsIn(about) >= starsIn(wish) &&
    (wish?.Modifiers ?? []).every((text) => {
      const [kind, least] = [letters(text), amountIn(text)];
      if (least === null) return has.has(kind);
      const [own, better] = [has.get(kind) ?? (/x\d/.test(text) ? 1 : 0), LOWER.has(kind) ? -1 : 1];
      return own * better >= least * better;
    })
  );
}

/** What is on the beequip of this bee, or null when that isn't something that can be sold. */
function aboutBeequip(bee) {
  const bonuses = Array.isArray(bee.Modifiers) ? bee.Modifiers.slice(0, 15).map((text) => bonusOf(bee.Beequip, text)) : [null];
  if (bonuses.includes(null)) return null;
  const about = { Potential: /^[0-5]\/5$/.test(bee.Potential) ? bee.Potential : '', Modifiers: bonuses };
  if (isCount(bee.Waxes, 5, 0)) {
    about.Waxes = bee.Waxes;
    about.WaxKinds = Array.isArray(bee.WaxKinds) ? bee.WaxKinds.filter((wax) => WAXES.has(wax)).slice(0, 5) : [];
  }
  return JSON.stringify(about);
}

/** What somebody collected: how many they have of every sticker, and their bees. The beequips that no bee wears come after those, in
 * the same order as in the app: beequips_of() in mine.py. */
const bookOf = (mine) => new Map(Object.entries(isObject(mine?.book) ? mine.book : {}).filter(([name, amount]) => STICKERS.has(name) && isCount(amount, 1e6)));
const hiveOf = (mine) => {
  const all = (name) => (Array.isArray(mine?.[name]) ? mine[name].filter(isObject) : []);
  return [...all('hive'), ...[...all('case'), ...all('storage')].map((one, i) => ({ ...one, Column: 0, Row: i + 1 }))];
};

/** How many of everything there is in that, by keyOf(). Without the kinds of things that weren't in there at all, because then
 * nobody knows. */
function having(mine) {
  const [has, hive] = [bookOf(mine), hiveOf(mine)];
  for (const bee of hive) {
    const about = BONUSES.has(bee.Beequip) ? aboutBeequip(bee) : null;
    if (about) has.set(keyOf(bee.Beequip, about), (has.get(keyOf(bee.Beequip, about)) ?? 0) + 1);
  }
  return { has, book: isObject(mine?.book), hive: hive.some(({ Column }) => Column) };
}
const keyOf = (item, about) => (about ? `${item} ${about}` : item);

/** What is the same thing of somebody: every sticker of a kind, exactly that beequip, or everything of a kind that they want to
 * have. The first one is for in the database, where `buying` is the column that says that they want it. */
export const THING = (buying) => `CASE ${buying} WHEN 1 THEN 'wanted ' || item ELSE item || COALESCE(' ' || about, '') END`;
export const thingOf = (buying, item, about) => (buying ? `wanted ${item}` : keyOf(item, about));

const isThere = (bee, place) => bee.Column === place[0] && bee.Row === place[1];

/** The beequip in this place: what is on it, or why it can't be sold. */
function beequipOf(mine, item, place) {
  const bee = isPlace(place) && hiveOf(mine).find((one) => one.Beequip === item && isThere(one, place));
  const about = bee ? aboutBeequip(bee) : null;
  return about ? { about } : { why: bee ? 'unknown' : 'gone' };
}

/** Somebody answers a listing of something that is wanted, with what they have. Gives what is on that, or why it can't be. */
export function answerWith(mine, { item, amount, about }, place) {
  if (!BONUSES.has(item)) return (having(mine).has.get(item) ?? 0) >= amount ? { about: null } : { why: 'gone' };
  const found = beequipOf(mine, item, place);
  return found.about && !meets(JSON.parse(about ?? 'null'), JSON.parse(found.about)) ? { why: 'too few stars' } : found;
}

/** The price in a letter, or null when it isn't right. `about` reads what it says about a beequip. */
function priceIn(letter, about) {
  const { signs, wants } = isObject(letter) ? letter : {};
  if (!isCount(signs, 9999, 0) || !Array.isArray(wants) || wants.length > ITEMS || !(signs || wants.length)) return null;
  const items = [];
  for (const one of wants) {
    const [name, amount, more] = Array.isArray(one) ? one : [];
    if (!isItem(name) || !isCount(amount, 99)) return null;
    const read = more === undefined ? null : BONUSES.has(name) && amount === 1 ? about(name, more) : undefined;
    if (read === undefined) return null;
    items.push(read ? [name, 1, read] : [name, amount]);
  }
  const named = items.map(([name]) => name).filter((name) => STICKERS.has(name)); // no two beequips are the same, but these are
  return new Set(named).size === named.length ? { signs, wants: items } : null;
}
/** Of what somebody asks for, it says what a beequip needs to have. And of what they give, it says the place of a beequip. */
const askedIn = (letter) => priceIn(letter, wishOf);
export const givenIn = (letter) => priceIn(letter, (_, place) => (isPlace(place) ? place : undefined));

/** Takes this out of what somebody has, and gives the price with what is on their beequips. Or `why` they can't give it. Every item
 * is [name, how many, which ones]. That last one says of a beequip whether it can be this one, by its place and what is on it. */
function taken(mine, signs, items) {
  const [book, names, wants] = [bookOf(mine), new Set(items.map(([name]) => name)), []];
  const worn = hiveOf(mine)
    .filter((bee) => names.has(bee.Beequip))
    .map((bee) => ({ bee, about: JSON.parse(aboutBeequip(bee)) }));
  for (const [name, amount, fits] of items) {
    if (STICKERS.has(name)) {
      if (!(book.get(name) >= amount)) return { why: 'gone' };
      book.set(name, book.get(name) - amount);
      wants.push([name, amount]);
      continue;
    }
    for (let i = 0; i < amount; i++) {
      const at = worn.findIndex(({ bee, about }) => bee.Beequip === name && fits(bee, about));
      if (at < 0) return { why: 'gone' };
      const [{ about }] = worn.splice(at, 1);
      if (!about) return { why: 'unknown' };
      wants.push([name, 1, about]);
    }
  }
  const left = [...book].reduce((sum, [name, amount]) => sum + (isSign(name) ? amount : 0), 0);
  return left >= signs ? { signs, wants } : { why: 'gone' };
}

/** What somebody gives, with the beequips that they chose for that. */
export function given(mine, { signs, wants }) {
  const which = (place) => (bee, about) => (place ? isThere(bee, place) : about);
  return taken(mine, signs, wants.map(([name, amount, place]) => [name, amount, which(place)]));
}

/** What somebody gives who pays what is asked. `places` are of the beequips that they chose, and without those it's the first one
 * that is good enough. */
export function paid(mine, { signs, wants }, places = []) {
  const all = wants.flatMap(([name, amount, wish]) => (BONUSES.has(name) ? Array(amount).fill([name, 1, wish ?? null]) : [[name, amount]]));
  let next = 0;
  const which = (wish, place) => (bee, about) => about && (!place || isThere(bee, place)) && meets(wish, about);
  return taken(mine, signs, all.map(([name, amount, wish]) => (BONUSES.has(name) ? [name, 1, which(wish, places[next++])] : [name, amount])));
}

/** These listings are new or different now, or they go away. Then everybody hears that, see marketAfter(). So when they go away, this comes
 * first. Gives their numbers. */
export const different = (market, which, ...values) =>
  market.ask(`INSERT INTO changed (offer) SELECT id FROM offers WHERE ${which} RETURNING offer`, ...values).map(({ offer }) => offer);

/** To how many different people ?1 sold something. */
const REP = `(SELECT COUNT(DISTINCT buyer) FROM trades WHERE seller = ?1 AND state = 'done')`;
export const newRep = (market, person) => market.ask(`UPDATE sellers SET rep = ${REP} WHERE id = ?1`, person);

/** Somebody sells something or answers a listing, so from now on they're in the table sellers. What is there stays right by stillHere(). */
export const isHere = (market, { id, username, name }) =>
  market.ask(
    `INSERT INTO sellers (id, username, name, seen, rep) SELECT ?1, ?2, ?3, ?4, ${REP} WHERE NOT EXISTS (SELECT 1 FROM sellers WHERE id = ?1)`,
    id,
    username,
    name,
    now(),
  );

const isLocked = (market, person) => market.one('SELECT locked FROM sellers WHERE id = ?1', person)?.locked > now();

/** When a trade of a thing just went wrong, a new listing of it isn't in the Market right away either. The same goes for something that you
 * unlisted while its price had to stay. Gives from when it is there, and why. */
const waits = (market, person, thing) =>
  market.one(
    `SELECT until AS shows, why FROM (
       SELECT at + ${OUT} AS until, why FROM faults WHERE person = ?1 AND thing = ?3
       UNION ALL SELECT until, 'unlisted' FROM unlisted WHERE person = ?1 AND thing = ?3
     ) WHERE until > ?2 ORDER BY until DESC LIMIT 1`,
    person,
    now(),
    thing,
  ) ?? { shows: 0, why: null };

/** The version of the Market as it is now. */
export const versionOf = (market) => market.one('SELECT MAX(version) AS version FROM changed').version;

/** What is different in the Market after this version: {version, offers, wanted, gone}. When that is nothing, it's only {version}. With
 * `after` 0, or when nobody knows that anymore, it's everything that is there, without `gone`. What people want to buy is apart from the
 * rest. With `there`, every listing says whether that one has HiveHub open now. And `fixed` is for how many seconds its price still stays.
 * When `whole` is true it's always everything, and when it's false never: then that is only {version} too. */
export function marketAfter(market, after, { whole, there } = {}) {
  const [{ first }, version] = [market.one('SELECT MIN(version) AS first FROM changed'), versionOf(market)];
  const everything = whole || !(after >= first - 1 && after < version);
  if (version === after || (everything && whole === false)) return { version };
  const about = `item, about, amount, signs, wants, buying, ?2 - since AS age, ${FIXED} AS fixed, seller, name, username, rep, away`;
  const all = `SELECT offers.id, ${about} FROM offers JOIN sellers ON sellers.id = seller WHERE shows <= ?2 ORDER BY offers.id DESC LIMIT ?1`;
  const some = `SELECT one.offer AS id, ${about} FROM (SELECT DISTINCT offer FROM changed WHERE version > ?1) AS one
                  LEFT JOIN offers ON offers.id = one.offer AND shows <= ?2 LEFT JOIN sellers ON sellers.id = seller ORDER BY one.offer DESC`;
  const found = market.ask(everything ? all : some, everything ? SHOWN : after, now());
  const read = ({ buying, away, fixed, ...one }) => {
    const online = there && { online: there.has(one.seller) && !away };
    return { ...one, about: JSON.parse(one.about), wants: JSON.parse(one.wants), ...(fixed && { fixed }), ...online };
  };
  const listed = (kind) => found.filter((one) => one.buying === kind).map(read);
  const gone = found.filter((one) => one.item === null).map(({ id }) => id);
  return { version, offers: listed(0), wanted: listed(1), ...(!everything && { gone }) };
}

/** Who of these people has something in the Market, and isn't away. */
export const listedOf = (market, people) =>
  market
    .ask(
      `SELECT id FROM sellers WHERE id ${IN('?1')} AND away = 0 AND EXISTS (SELECT 1 FROM offers WHERE seller = sellers.id AND shows <= ?2)`,
      JSON.stringify([...people]),
      now(),
    )
    .map(({ id }) => id);

/** POST /market {item, bee, amount, signs, wants, instead}. `bee` is the place of the beequip, and `instead` the number of the
 * listing that you change. For something that you want to buy it's {item, buying, about, amount, ...}, and then the price is what
 * you give. With only {again: 12} something of yours that is out comes back. Gives {id, left, why}, and `left` is how many seconds that
 * still takes, see waits(). */
export function offer(market, { person, me, letter }) {
  if (letter.again !== undefined) {
    if (!isCount(letter.again, Number.MAX_SAFE_INTEGER)) return no(400, 'this is not an offer');
    return isLocked(market, person) ? no(409, 'locked') : listAgain(market, person, letter.again);
  }
  const [buying, beequip] = [letter.buying ? 1 : 0, BONUSES.has(letter.item)];
  const wish = buying && beequip ? wishOf(letter.item, letter.about ?? null) : null;
  let price = buying ? givenIn(letter) : askedIn(letter);
  const fine = !letter.instead || isCount(letter.instead, Number.MAX_SAFE_INTEGER);
  const right = fine && price && wish !== undefined && isItem(letter.item) && isCount(letter.amount, buying && beequip ? 1 : 999);
  if (isLocked(market, person)) return no(409, 'locked');
  if (!right) return no(400, 'this is not an offer');
  const mine = JSON.parse(me.mine ?? 'null');
  let about = wish && JSON.stringify(wish);
  if (buying) {
    price = given(mine, price);
    if (price.why) return no(409, price.why);
  } else if (beequip) {
    const found = beequipOf(mine, letter.item, letter.bee);
    if (found.why) return no(409, found.why);
    about = found.about;
  }
  // You can't sell more than you have, and you can want exactly the same only once.
  const others = market.one(
    'SELECT COUNT(*) AS many, COALESCE(SUM(amount), 0) AS amount FROM offers WHERE seller = ?1 AND item = ?2 AND about IS ?3 AND buying = ?4 AND id <> ?5',
    person,
    letter.item,
    about,
    buying,
    letter.instead || 0,
  );
  const fits = buying ? !others.many : others.amount + letter.amount <= (having(mine).has.get(keyOf(letter.item, about)) ?? 0);
  const values = [about, letter.amount, price.signs, JSON.stringify(price.wants), now()];
  if (letter.instead) {
    const old = market.one(
      `SELECT about, ${FIXED} AS fixed FROM offers WHERE id = ?1 AND seller = ?3 AND item = ?4 AND buying = ?5`,
      letter.instead,
      now(),
      person,
      letter.item,
      buying,
    );
    if (old?.fixed) return no(409, 'too soon');
    if (!old || !fits || (!buying && old.about !== about)) return no(409, old && buying ? 'already' : 'gone');
    market.ask('UPDATE offers SET about = ?2, amount = ?3, signs = ?4, wants = ?5, priced = ?6 WHERE id = ?1', letter.instead, ...values);
    different(market, 'id = ?1', letter.instead);
    market.tell([person]);
    return answer({ id: letter.instead });
  }
  if (market.one('SELECT COUNT(*) AS many FROM offers WHERE seller = ?1', person).many >= MOST) return no(409, 'too many');
  if (!fits) return no(409, buying ? 'already' : 'gone');
  isHere(market, { ...me, id: person });
  const { shows, why } = waits(market, person, thingOf(buying, letter.item, about));
  const listed = market.one(
    `INSERT INTO offers (about, amount, signs, wants, priced, since, seller, item, buying, shows, why)
       VALUES (?1, ?2, ?3, ?4, ?5, ?5, ?6, ?7, ?8, ?9, ?10) RETURNING id, shows, why`,
    ...values,
    person,
    letter.item,
    buying,
    shows,
    why,
  );
  return isListed(market, person, listed);
}

/** What was out is in the Market again. */
function listAgain(market, person, id) {
  const one = market.one('SELECT item, about, buying FROM offers WHERE id = ?1 AND seller = ?2 AND shows IS NULL', id, person);
  if (!one) return no(409, 'gone');
  const { shows, why } = waits(market, person, thingOf(one.buying, one.item, one.about));
  market.ask('UPDATE offers SET since = ?2, shows = ?3, why = ?4 WHERE id = ?1', id, now(), shows, why);
  return isListed(market, person, { id, shows, why });
}

function isListed(market, person, { id, shows, why }) {
  if (!shows) different(market, 'id = ?1', id);
  market.tell([person]);
  return answer({ id, left: Math.max(0, shows - now()), ...(shows && { why }) });
}

/** These listings are out until they list them again. ?1 in `which` has to be `value`. Gives whose they are. */
export function unlist(market, which, value, why) {
  different(market, `shows IS NOT NULL AND ${which}`, value);
  const out = market.ask(`UPDATE offers SET shows = NULL, why = ?2 WHERE shows IS NOT NULL AND ${which} RETURNING seller`, value, why);
  return out.map(({ seller }) => seller);
}

/** What nobody wanted for a month. */
export const unlistOld = (market) => unlist(market, 'since < ?1', now() - MONTH, 'month');

/** Takes some of somebody's listings out of the Market. Gives the numbers of the ones that were really theirs. */
function takeAway(market, person, ids) {
  const [which, values] = [`seller = ?1 AND id ${IN('?2')}`, [person, JSON.stringify(ids)]];
  const gone = different(market, which, ...values);
  market.ask(`DELETE FROM offers WHERE ${which}`, ...values);
  return gone;
}

/** DELETE /market?id=12. Only your own. Gives what is gone. When its price had to stay, a new listing of the same thing waits for that. */
export function takeOut(market, person, id) {
  market.ask(
    `INSERT INTO unlisted (person, thing, until) SELECT seller, ${THING('buying')}, ?2 + ${FIXED} FROM offers WHERE id = ?1 AND seller = ?3 AND ${FIXED}
       ON CONFLICT (person, thing) DO UPDATE SET until = MAX(until, excluded.until)`,
    id,
    now(),
    person,
  );
  return takeAway(market, person, [id]);
}

/** Whether somebody still has what they give for something. When it isn't known, they do. */
function stillGives(mine, signs, wants, book, hive) {
  const [beequips, others] = [wants.some(([name]) => BONUSES.has(name)), signs || wants.some(([name]) => STICKERS.has(name))];
  if ((beequips && !hive) || (others && !book)) return true;
  const same = (about) => (_, other) => other && (!about || JSON.stringify(about) === JSON.stringify(other));
  return !taken(mine, signs, wants.map(([name, amount, about]) => [name, amount, same(about)])).why;
}

/** Somebody collected their data again, so what they don't have anymore goes out. The newest offers first. Gives their numbers. */
export function onlyWhatIsThere(market, person, mine) {
  const all = market.ask('SELECT id, item, about, amount, signs, wants, buying FROM offers WHERE seller = ?1 ORDER BY id', person);
  if (!all.length) return [];
  const { has, book, hive } = having(mine);
  const gone = all.filter(({ item, about, amount, signs, wants, buying }) => {
    if (buying) return !stillGives(mine, signs, JSON.parse(wants), book, hive);
    if (about ? !hive : !book) return false;
    const left = (has.get(keyOf(item, about)) ?? 0) - amount;
    if (left >= 0) has.set(keyOf(item, about), left);
    return left < 0;
  });
  return gone.length ? takeAway(market, person, gone.map(({ id }) => id)) : [];
}

/** Somebody uses HiveHub today. With `names` they logged in just now, and those can be other ones than before. */
export function stillHere(market, { person, names }) {
  market.ask('UPDATE sellers SET seen = ?2 WHERE id = ?1', person, now());
  if (!names) return;
  const other = market.one(
    'UPDATE sellers SET username = ?2, name = ?3 WHERE id = ?1 AND (username <> ?2 OR name <> ?3) RETURNING id',
    person,
    names.username,
    names.name,
  );
  if (other && different(market, 'seller = ?1', person).length) market.tell();
}

/** Everybody who is gone, together with what they offer. But not who can't use the Market now, because then they could again. */
export function forgetOldSellers(market) {
  const old = market.ask('SELECT id FROM sellers WHERE seen < ?1 AND locked < ?2', now() - LASTS, now());
  const ids = JSON.stringify(old.map(({ id }) => id));
  different(market, `seller ${IN('?1')}`, ids);
  market.ask(`DELETE FROM offers WHERE seller ${IN('?1')}`, ids);
  market.ask(`DELETE FROM sellers WHERE id ${IN('?1')}`, ids);
}

/** Only the last changes are interesting. The newest one always stays, because that is the version of the Market. And what somebody unlisted
 * doesn't have to wait anymore by now. */
export function forgetOldChanges(market) {
  market.ask(`DELETE FROM changed WHERE version <= (SELECT MAX(version) FROM changed) - ${KEPT}`);
  market.ask('DELETE FROM unlisted WHERE until < ?1', now());
}
