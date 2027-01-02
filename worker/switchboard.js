/*
 * The switchboard. Every HiveHub that is open has a line to it, as long as somebody is logged in there. So an app doesn't have to ask
 * again and again whether something is different. It hears that at once, and everything goes over this one line:
 *
 *   {trades, you}        its trades, how this person stands in the Market, and what they have there themselves
 *   {past}               a trade that was done just now, for in the tab Account
 *   {newest}             there is a newer version of the app
 *   {done, collected}    only for a new line: how many trades they did, and when the newest of what they collected is from
 *   {market}             what is new, different or gone in the Market, and who came or went. Only as long as somebody has that open there
 *
 * When somebody opens the Market, the app says {market: 1012}: the version that it had the last time. So with one question it has
 * everything again that it missed, and after that it hears every change. When it's closed it says {market: null}.
 *
 * And who has a line, has a green monitor in the Market.
 *
 * There is only one of it, for everybody (a Durable Object), and the whole Market is inside (worker/tables.js). So everything that people do
 * there happens here, one thing after the other. It sleeps until something happens, and the lines stay open then. The app says "ping" every
 * minute, and gets "pong" without waking it up. So all of this costs almost nothing. A line that is silent is closed as soon as there is
 * something to say, so nobody misses anything without knowing it: the app makes a new one, and hears it then.
 *
 * It also has the alarm for everything that has to be done in time (worker/rules.js). So that goes on when nobody is there.
 */
import { forgetOldChanges, forgetOldSellers, listedOf, marketAfter, offer, onlyWhatIsThere, stillHere, takeOut, unlistOld, versionOf } from './market.js';
import { prices } from './prices.js';
import { forgetOldFaults, standingOf } from './rules.js';
import { Market } from './tables.js';
import { answer, tooOften } from './talk.js';
import { asPast, forgetOldTrades, history, howMany, nextTime, offersGone, setAway, settle, startClocks, trade, tradesOf } from './trades.js';
import { isNewer } from './updates.js';

const SILENT = 150 * 1000; // milliseconds without a ping. Then that computer went to sleep, or lost its internet
const IS_OPEN = 1;
const UPDATES = 'updates'; // the lines of apps that want to hear about a newer version

/** These listings of this person are gone. */
function tellGone(market, person, gone) {
  if (gone.length) market.tell([person, ...offersGone(market, gone)]);
}

/** Once a day it forgets what nobody needs anymore. */
function daily(market) {
  forgetOldSellers(market);
  const heard = [...offersGone(market, null, false), ...forgetOldTrades(market)];
  forgetOldFaults(market);
  heard.push(...unlistOld(market));
  forgetOldChanges(market);
  market.tell(heard);
}

/** What the rest of the Worker can ask the Market, with a letter: see askMarket() in talk.js. `there` is who has HiveHub open. */
const TELLS = {
  look: (market, { after, whole }, there) => ({ ...marketAfter(market, after, { whole }), online: listedOf(market, there) }),
  prices: (market, { item }) => prices(market, item),
  account: (market, { person, after }) => history(market, person, after),
};
/** And what it can do there. */
const DOES = {
  offer,
  trade,
  without: (market, { person, id }) => tellGone(market, person, takeOut(market, person, id)),
  collected: (market, { person, mine }) => tellGone(market, person, onlyWhatIsThere(market, person, mine)),
  here: stillHere,
  daily,
};

function say(lines, what) {
  const words = JSON.stringify(what);
  for (const line of lines) {
    try {
      line.send(words);
    } catch {
      // it was closed just now
    }
  }
}

function hangUp(line) {
  try {
    line.close();
  } catch {
    // it was closed already
  }
}

export class Switchboard {
  constructor(state, env) {
    this.state = state;
    this.env = env;
    this.market = new Market(state.storage);
    state.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));
  }

  /** Only the rest of the Worker can ask this, see talk.js. */
  async fetch(request) {
    const { pathname, searchParams } = new URL(request.url);
    const what = pathname.slice(1);
    if (what === 'line') {
      const [person, collected] = ['person', 'collected'].map((name) => Number(searchParams.get(name)) || 0);
      return this.connect(person, searchParams.get('version'), collected, searchParams.get('market'));
    }
    const letter = await request.json();
    if (TELLS[what]) return answer(TELLS[what](this.market, letter, this.there()));
    const said = what === 'newest' ? await this.publish(letter) : await this.act((market) => DOES[what](market, letter));
    return said instanceof Response ? said : answer(said ?? {});
  }

  /** Something happens in the Market: all of it, or nothing at all when there is a problem. Everybody who has to, hears about it right after
   * that. Nothing else can come in between, so something old never comes after something new. */
  async act(what) {
    const { market } = this;
    const before = versionOf(market);
    market.news = null;
    const said = this.state.storage.transactionSync(() => what(market));
    if (market.news) {
      try {
        this.giveNews(market.news, before);
      } catch (problem) {
        console.error(problem); // it did happen, so that isn't a reason to say that it didn't work
      }
      await this.setAlarm();
    }
    return said;
  }

  /** The lines that work, of everybody or of one person. */
  lines(person) {
    const works = (line) => {
      if (line.readyState !== IS_OPEN) return false;
      const heard = Math.max(line.deserializeAttachment()?.at ?? 0, this.state.getWebSocketAutoResponseTimestamp(line)?.getTime() ?? 0);
      const isThere = heard > Date.now() - SILENT;
      if (!isThere) hangUp(line);
      return isThere;
    };
    return this.state.getWebSockets(...(person ? [String(person)] : [])).filter(works);
  }

  /** The numbers of who is there. */
  there() {
    return new Set(this.lines().map((line) => Number(this.state.getTags(line)[0])));
  }

  /** `version` is the one of that app. Old apps don't say it, and don't understand it when they hear about a newer one. When somebody has
   * the Market open already, `market` is the version of it that is there. Version 0.38 always says that. */
  async connect(person, version, collected, market) {
    const isNew = !this.there().has(person);
    const { 0: theirs, 1: ours } = new WebSocketPair();
    this.state.acceptWebSocket(ours, version ? [String(person), UPDATES] : [String(person)]);
    ours.serializeAttachment({ at: Date.now() });
    await this.act((all) => all.tell([person], { moved: isNew ? [person] : [], opened: person, collected }));
    if (market) await this.look(ours, market);
    const newest = version && (await this.state.storage.get('newest'));
    if (newest && isNewer(newest.version, version)) say([ours], { newest });
    return new Response(null, { status: 101, webSocket: theirs });
  }

  /** There is another version of the app. Everybody who is there hears it now, and the others when they open HiveHub. */
  async publish(newest) {
    const before = await this.state.storage.get('newest');
    if (before && !isNewer(newest.version, before.version)) return;
    await this.state.storage.put('newest', newest);
    say(this.state.getWebSockets(UPDATES), { newest });
  }

  /** Somebody opened or closed the Market. That is the only thing that an app says. */
  async webSocketMessage(line, words) {
    try {
      const said = JSON.parse(words);
      if ('market' in said) await this.look(line, said.market);
    } catch (problem) {
      console.error(problem); // the app asks it in another way when it doesn't hear anything
    }
  }

  async webSocketClose(line) {
    const person = Number(this.state.getTags(line)[0]);
    hangUp(line);
    if (this.there().size && !this.lines(person).some((one) => one !== line)) await this.act((market) => market.tell([], { moved: [person] }));
  }

  async webSocketError(line) {
    await this.webSocketClose(line);
  }

  /** The time of something is over. Cloudflare tries this again by itself when there is a problem. */
  async alarm() {
    await this.act(settle);
  }

  /** For when the first of all those times is over. That is in whole seconds, and in the last one there is still time. */
  async setAlarm() {
    const set = await this.state.storage.getAlarm();
    const next = nextTime(this.market);
    if (next !== null && (next + 1) * 1000 !== set) await this.state.storage.setAlarm((next + 1) * 1000);
  }

  /** Gives these people their trades and how they stand in the Market, as far as they are there. And who has the Market open hears what
   * changed in it since the version `before`.
   *
   *   moved     who came or went, or is away or back. That is also news for who they trade with, and for who sees their listings
   *   past      the trades that are done now
   *   clicked   who did something just now, so they aren't away anymore
   *   opened    who has a new line, and `collected` is for that one
   */
  giveNews({ people, moved = [], past = [], clicked, opened, collected }, before) {
    const { market } = this;
    const [there, moves, found] = [this.there(), new Set(moved), new Map()];
    const look = (who) => {
      const ids = [...new Set(who)].filter((person) => there.has(person) || moves.has(person));
      if (!ids.length) return;
      const [trades, standing] = [tradesOf(market, ids), standingOf(market, ids)];
      for (const person of ids) {
        const { listed = false, away = false, you = { offers: [] } } = standing.get(person) ?? {};
        found.set(person, { trades: trades.get(person), you, listed, away, here: there.has(person) && !away });
      }
    };
    if (there.has(clicked) && setAway(market, clicked, 0)) moves.add(clicked);
    look([...people, ...moves]);
    look([...moves].flatMap((person) => found.get(person).trades.map(({ other }) => other)).filter((person) => !found.has(person)));
    // When two people are both there now, the time starts for what they have to do.
    const isOnline = (trade) => there.has(trade.other) && !trade.away;
    const starts = (trade) => trade.left === null && isOnline(trade) && (trade.state === 'yes' || (trade.state === 'asked' && !trade.offered));
    const together = [...found.values()].flatMap(({ here, trades }) => (here ? trades.filter(starts) : []));
    if (together.length) look(startClocks(market, together.map(({ id }) => id)));
    for (const [person, { trades, you }] of found) {
      const shown = trades.map(({ away, ...one }) => ({ ...one, online: isOnline({ ...one, away }) }));
      const theirs = past.filter(({ seller, buyer }) => seller === person || buyer === person).map((one) => asPast(one, person));
      const first = person === opened && { done: howMany(market, person), collected };
      say(this.lines(person), { trades: shown, you, ...(theirs.length && { past: theirs }), ...first });
    }
    const sellers = [...moves].filter((person) => found.get(person).listed);
    const [came, left] = [true, false].map((here) => sellers.filter((person) => found.get(person).here === here));
    const lines = this.lines().filter((line) => line.deserializeAttachment()?.market);
    if (lines.length && (came.length || left.length || versionOf(market) !== before)) say(lines, { market: { ...this.changes(before), came, left } });
  }

  // ---------------------------------------------------------- who has the Market open

  /** The Market is open in this app now, where it has the version `has`. So first it hears what it missed, and after that every change. With
   * null it was closed. */
  look(line, has) {
    return this.inTurn(async () => {
      if (has !== null && (await tooOften(this.env.MINE_RATE_LIMIT, this.state.getTags(line)[0]))) return;
      line.serializeAttachment({ at: Date.now(), ...(has !== null && { market: true }) });
      if (has !== null) say([line], { market: { ...this.changes(Number(has)), online: listedOf(this.market, this.there()) } });
    });
  }

  /** One after the other, because somebody can close it before the first answer is there. */
  async inTurn(what) {
    const before = this.busy;
    this.busy = (async () => {
      await before?.catch(() => {});
      await what();
    })();
    await this.busy;
  }

  /** What is different in the Market since the version `from`. When that is too long ago it only says the newest version, and then the app
   * has to get everything again. */
  changes(from) {
    const news = marketAfter(this.market, from, { whole: false, there: this.there() });
    return news.gone || news.version === from ? { from, ...news } : news;
  }
}
