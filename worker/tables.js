/*
 * The tables of the Market. They are in the switchboard itself (worker/switchboard.js), in a database that only that one can reach. So
 * every question is answered at once, and nothing else can happen in between. That's why nobody can be faster than the rules.
 *
 * Every step is done once, as soon as the new code is there. So never change one that was online: a new one comes below it.
 * All times are in seconds since 1970, and a person is their number at Roblox.
 */
const STEPS = [
  `
-- Everybody who has something in the Market, or had, and who answered somebody else. Their names are public at Roblox. seen is when they
-- used HiveHub for the last time, and that is only written once a day. rep is to how many different people they sold something. away is 1
-- for who didn't answer in time, until they click something in HiveHub. And until locked they can't sell or buy.
CREATE TABLE sellers (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL,
  name TEXT NOT NULL,
  seen INTEGER NOT NULL,
  rep INTEGER NOT NULL DEFAULT 0,
  away INTEGER NOT NULL DEFAULT 0,
  locked INTEGER NOT NULL DEFAULT 0
) STRICT;

-- What they offer, or what they want to have when buying is 1. The price is a number of Star Signs, and wants: a few items as JSON, such as
-- [["Kazoo", 1]]. When somebody wants to have something, that is what they give for it. Of a beequip, about is what is on that one as
-- JSON, or what it needs to have at least.
--   since    when they listed it, or listed it again
--   priced   when they set this price, because it stays for 5 minutes
--   shows    from when everybody sees it. It's 0 when that is now, and empty when it's out until they list it again
--   why      why it's out
CREATE TABLE offers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  seller INTEGER NOT NULL,
  buying INTEGER NOT NULL,
  item TEXT NOT NULL,
  about TEXT,
  amount INTEGER NOT NULL,
  signs INTEGER NOT NULL,
  wants TEXT NOT NULL,
  since INTEGER NOT NULL,
  priced INTEGER NOT NULL,
  shows INTEGER,
  why TEXT
) STRICT;
CREATE INDEX offers_of_seller ON offers (seller);
CREATE INDEX offers_out ON offers (shows) WHERE shows > 0;

-- What changed in the Market: the number of that change, and which offer is new, different or gone. The highest number is the version of the
-- Market. So who has it already only gets what changed after that. Only the last ones stay here.
CREATE TABLE changed (
  version INTEGER PRIMARY KEY AUTOINCREMENT,
  offer INTEGER NOT NULL
) STRICT;
-- Before this the Market was in a database of its own. This is higher than any version of that, so every app gets everything once.
INSERT INTO changed (version, offer) VALUES (1000000, 0);

-- What somebody unlisted while its price had to stay, and until when that was. A new offer of the same thing waits for that, because
-- otherwise this is a way to change a price too.
CREATE TABLE unlisted (
  person INTEGER NOT NULL,
  thing TEXT NOT NULL,
  until INTEGER NOT NULL,
  PRIMARY KEY (person, thing)
) STRICT, WITHOUT ROWID;

-- Somebody answers an offer: the buyer, or the seller when by_seller is 1. Everything about it is from that moment, so another price after
-- that doesn't change it. With offered it's what the buyer wants to give, and not what the seller asks.
--   asked    who has the offer still has to say yes or no
--   yes      they agreed, so now they both have to click Join
--   meeting  they are in server, or on the way: the number of a server at Roblox
--   done     they traded. Only these stay here
--   no       it was a no
--   stopped  one of them didn't want it anymore
--   gone     the offer isn't there anymore
--   late     there was no yes or no in time
--   missed   they agreed, but they didn't both click Join in time
--   failed   they both clicked Join, but nobody said in time that it's done
-- And the rest:
--   tell                  who still has to hear how it ended. When it's 0 that is both of them
--   until, ends           when somebody has to have done something, and when the whole trade has to be done. Both are empty as long as they
--                         aren't both there
--   seller_at, buyer_at   the server that each of them is in. It's empty as long as that one didn't click Join, and '' when nobody can come
--                         to them there. Once they are on their way, it says who is there already
--   said                  who said that it's done. The other one has to say that too
--   stuck                 the server where it didn't work. When they try it again, it's another one
--   fault                 by who it went wrong: the number of that one, 0 when nobody knows that, or -1 when it was both of them
--   worth                 what the price was worth in Star Signs, or nothing when nobody knew that
CREATE TABLE trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  state TEXT NOT NULL,
  changed INTEGER NOT NULL,
  seller INTEGER NOT NULL,
  seller_name TEXT NOT NULL,
  seller_username TEXT NOT NULL,
  buyer INTEGER NOT NULL,
  buyer_name TEXT NOT NULL,
  buyer_username TEXT NOT NULL,
  by_seller INTEGER NOT NULL,
  offer INTEGER NOT NULL,
  item TEXT NOT NULL,
  about TEXT,
  amount INTEGER NOT NULL,
  signs INTEGER NOT NULL,
  wants TEXT NOT NULL,
  offered INTEGER NOT NULL,
  tell INTEGER,
  until INTEGER,
  ends INTEGER,
  server TEXT,
  seller_at TEXT,
  buyer_at TEXT,
  said INTEGER,
  stuck TEXT,
  fault INTEGER,
  worth REAL
) STRICT;
-- What is going on of somebody is apart from what they did before. So it's just as fast for who traded a thousand times.
CREATE INDEX trades_of_offer ON trades (offer) WHERE state IN ('asked', 'yes', 'meeting');
CREATE INDEX trades_now_of_seller ON trades (seller) WHERE state <> 'done' OR tell IS NOT NULL;
CREATE INDEX trades_now_of_buyer ON trades (buyer) WHERE state <> 'done' OR tell IS NOT NULL;
CREATE INDEX trades_in_time ON trades (until) WHERE until IS NOT NULL OR ends IS NOT NULL;
CREATE INDEX trades_done ON trades (item) WHERE state = 'done';
CREATE INDEX trades_done_of_seller ON trades (seller, changed) WHERE state = 'done';
CREATE INDEX trades_done_of_buyer ON trades (buyer, changed) WHERE state = 'done';

-- Every time that a trade went wrong by somebody, see worker/rules.js. thing is what it was, when that was their own offer, and it's empty
-- when they answered one of somebody else. With sure it was really them. Three of them in a row are together one warning: then warning is the
-- id of the third one.
CREATE TABLE faults (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  person INTEGER NOT NULL,
  other INTEGER NOT NULL,
  thing TEXT,
  why TEXT NOT NULL,
  at INTEGER NOT NULL,
  sure INTEGER NOT NULL,
  warning INTEGER
) STRICT;
CREATE INDEX faults_of_person ON faults (person);

-- What an item is worth in Star Signs, going by the trades that are done and how many of those there were. Of a beequip it's also there for
-- every number of stars, such as "Kazoo 4". See worker/prices.js.
CREATE TABLE worth (
  item TEXT PRIMARY KEY NOT NULL,
  signs REAL NOT NULL,
  trades INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
`,
  `
-- Until version 0.46 all of this was a test. People could trade with themselves, and being locked only took 15 minutes. So those trades go away,
-- and what went wrong until now doesn't count. What everything is worth came from those trades too, so that starts again.
DELETE FROM trades WHERE seller = buyer;
DELETE FROM faults;
DELETE FROM worth;
UPDATE trades SET worth = NULL;
`,
];

/** The Market, as the rest of the code works with it. */
export class Market {
  constructor(storage) {
    Object.assign(this, { storage, news: null });
    storage.transactionSync(() => {
      this.ask('CREATE TABLE IF NOT EXISTS steps (step INTEGER PRIMARY KEY) STRICT');
      const { done } = this.one('SELECT COUNT(*) AS done FROM steps');
      for (let i = done; i < STEPS.length; i++) {
        this.ask(STEPS[i].trim());
        this.ask('INSERT INTO steps (step) VALUES (?1)', i + 1);
      }
    });
  }

  /** Does this in the database, and gives the rows that come out of it. ?1 in the words is the first value. */
  ask(words, ...values) {
    return this.storage.sql.exec(words, ...values).toArray();
  }

  /** The first of those rows, or nothing when there is none. */
  one(words, ...values) {
    return this.ask(words, ...values)[0];
  }

  /** Something changed in the trades of these people, or in the Market. Everybody who has HiveHub open hears what that is as soon as this is
   * done, and the others when they open it. For `more` see giveNews() in the switchboard. */
  tell(people = [], more = {}) {
    this.news = { people, ...more };
  }
}
