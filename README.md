# HiveHub

Shows your hive of Bee Swarm Simulator. **Inspect hive** plays a macro in the game that reads every bee, with its
bond, beequip and hive combo. After that it reads your stickers, and the beequips that no bee wears. A click on a bee
shows its card, with its hive bonus, bond and abilities. You can also change it: click a slot, or the tab Edit on the card
of a bee. **Undo** takes back the last 20 things that you changed, one by one. **Clear** empties the hive, and **Load hive**
shows your own hive again. At the bottom right is [the level of the hive](#the-level-of-the-hive), with how much honey a higher one
costs. Collectables has all hive combos, stickers and beequips of the game, with a check on the stickers in your Sticker Stack. User has
all your own beequips and your Sticker Book, and Market what everybody wants to sell and to buy. Character > Honey shows your total honey
over time, and Character > Equipment the buffs that stay, your vouchers, what you wear, your badges and all of your Character Stats. With
**Log in** it knows who you are on Roblox. Then what you collected is also on your other computers, and you can sell it. User > Account
shows your avatar and everything that you sold and bought.

[Download the newest version](https://github.com/bartm6/HiveHub/releases/latest/download/HiveHub.zip),
open the zip and start HiveHub.exe. After that it finds new versions by itself.


## Commands

Use these in a terminal in this folder. They need Git and Node.js, and nothing else.

| Command | What it does |
| --- | --- |
| `npm run deploy` | Publishes what is in this folder as the next version |
| `npm run return` | Lists the versions you can go back to |
| `npm run return 0.05` | Puts version 0.05 back in this folder. `last` and `previous` work too |
| `npm run check` | Looks for mistakes, without publishing anything |
| `npm run dev` | Starts HiveHub from these files. Needs Python 3.13 from python.org |
| `npm run build` | Makes dist/HiveHub.exe. Needs Python 3.13 from python.org |

**The first time** you only need `npm run deploy`. It connects the folder to this repository by itself.

**What deploy does:** first it updates the part on [Cloudflare](#cloudflare). Then it counts the version up (0.01, 0.02 ...
0.99, 0.100), saves the files on GitHub, and GitHub checks the code, makes HiveHub.exe and tries it. Only when all of that
works, the version is published and gets its tag. When it doesn't, nobody gets it. Fix it and run `npm run deploy` again, and it
keeps the same number. A test that goes wrong there gets one more try first, because that computer can be very busy.

**Going back:** `npm run return 0.05` only changes this folder, so you can try it first. `npm run deploy`
then publishes it as a new version. Changes that you didn't save are put aside with `git stash`. The part on Cloudflare stays the
newest one, because its tables can't go back and it works with every version of the app. How a version is published stays the newest too.

The branch [activity-log](https://github.com/bartm6/HiveHub/tree/activity-log/log) says what happened and when.


## Updates

When there is a newer version, a block slides in from the right to download and start it. Who is logged in sees that right away:
as soon as GitHub published a version, it says that to Cloudflare, and that tells it to every HiveHub that is open. To be sure, HiveHub
also looks at the releases page itself: when it starts, and once an hour. Without a line to Cloudflare it does that every 2 minutes, and
when you come back to its window. That only works while this repository is public.
The version and its date are in app-version.json. Only `npm run deploy` changes that file.


## Logging in

You log in on Roblox's own page in your browser, so HiveHub never sees your password. After that Roblox tells it your
number, your name, your username and how your character looks.

With that you also have an account of HiveHub. What Inspect hive finds is kept there: your hive, the beequips in your Beequip
Case and in the Beequip Storage, your Sticker Book and your Sticker Stack, and what is in the tab Equipment. On another computer you
only have to log in to have it there too. The newest always counts, so it doesn't matter on which computer you collected it. Without
internet, or when you don't log in, everything stays on your own computer.

Roblox knows HiveHub as [one of your apps](https://create.roblox.com/dashboard/credentials?activeTab=OAuthTab). The settings
there have to be the same as in hivehub/roblox.py:

| At Roblox | In roblox.py |
| --- | --- |
| Client ID | `CLIENT` |
| Redirect URL | `BACK`, so `http://localhost:43117/login` |
| Permissions | `openid` and `profile` |

The secret of that app isn't needed. Never put it in this repository.


## The Market

Everybody can look in the Market. At the left is every sticker or beequip, and a click on it shows its listings. A beequip becomes
a card then, where you choose how many stars it needs to have, which bonuses, and how much of those at least. It starts with the
lowest that every one has, and you only see the listings that are at least that good. With the red X you go back. You can also
search for a player, and then you see everything of that one. There are two kinds: **Want to sell** and **Want to buy**, and those are
apart in Your listings too, with the number of them that you have. Above the listings of one item is a graph of its completed trades, in
Star Signs. When somebody paid with other items, those count for what they are worth: that comes from the trades where they were sold
themselves. As long as something in a price was never sold, that trade isn't in the graph yet.

To put something there, log in and click **New offer**. First you choose whether you want to sell or to buy, then what, and then
the price. For your own things you can also click **Sell** on their card in the tab User. A price is a number of Star Signs, up to
4 items, or both. Everybody can see your Roblox name and username with it, a star with your rep, and a monitor that is green as long as
you have HiveHub open.

- What you sell and what you give has to be yours, going by what Inspect hive found, and not more than you have. When it doesn't
  find that anymore, your listing goes out by itself.
- Of a beequip that you want, you can say what it needs to have: how many stars, which bonuses and how much of those at least. The
  bonuses that every one of them has are always there. Of your own beequips it's always what is really on them.
- A price that you set stays for 5 minutes, and until then **Change** is gray with a lock on it. You can unlist it, but when you put the
  same thing there again, that one waits until those 5 minutes are over.
- **Buy** only works when you have what they ask. What you don't have is red. With **Make an offer** you offer something else.
- One person can have 60 listings, and they go away after two weeks without using HiveHub. What nobody wanted for a month is out until
  you click **List again**.
- Your rep is to how many different people you sold something.

The names of the items come from beequips.json and stickers.json, on Cloudflare too. So nobody can put a text of their own in
the Market, and something new in those lists can be sold after `npm run deploy`.

**Trading:** the trade itself is in the game, and HiveHub brings the two people together.

1. Somebody clicks **Buy** or makes an offer, or clicks **Sell yours** at something that somebody else wants. With more of the same
   beequip you choose one. The other one gets a message on top of the game with Yes and No, or the next time that HiveHub is open.
   In that is everything that both of you give, with what is on every beequip.
   When more people ask you something at the same time, there is a list of them above it. A click on somebody shows that one.
2. After a yes, both have to click **Join** within two minutes. Those start when both have HiveHub open, and when neither of them is
   in the middle of another trade. When they don't both click it in time, nobody goes anywhere and the trade is on hold. The price
   stays the same, and with **Try again** the other one gets two new minutes.
3. Once both clicked it, HiveHub brings them together. The buyer goes to the server of the seller. When nobody can come there, the
   seller goes to the server of the buyer. Otherwise both go to a public server that is almost empty, from Roblox's own list. That
   is an ordinary Roblox link, so you leave the server that you're in. When it doesn't work there, **Try again** asks both of them
   to click Join once more, and then it's another server.
4. They trade there. One of them clicks **Done**, and then the other one says whether that is right. Without an answer in 5 minutes
   it is. Then the listing goes out of the Market, and with **Go back** you go to the server where you were.

Nobody can come to you when you aren't playing, or when you're in a private server. How many players are in a server can't be asked:
Roblox only shows 700 of all public servers. So HiveHub just tries it. When Roblox is open and you aren't in that server after 25
seconds, it's full, and then both go to one that is almost empty. That happens three times at most, and then you have to click.

Which server you are in comes from Roblox's own log in `%LOCALAPPDATA%\Roblox\logs`. HiveHub only looks for the lines about
servers in that, and when it wrote something for the last time. When you click Join, the number of your server goes to Cloudflare.
The other one only gets that to go there, and when the trade is done it's gone. It never sends anything else of that log.

**The rules**, so that a price in the Market is real. Cloudflare decides all of it by its own clock, in worker/rules.js. The app
only shows it, and before you click on something that has a price it says so.

- When somebody gives what you ask and you both have HiveHub open, you have 5 minutes to say yes. To an offer of something else you
  can always say no, and take your time for it.
- After a yes you have 15 minutes to trade, from when both can click Join.
- Say no, answer too late or don't come, and it's out of the Market for 15 minutes. After that it's back by itself. The third time in
  a row it's out until you click **List again**, and you get a warning. A trade that is done ends such a row.
- With 5 warnings in a month you can't sell or buy for a month.
- Who asks for something and then doesn't come, can't ask anybody for 15 minutes. The third time in a row that is a day, and a warning
  too. For the seller nothing happens then.
- When both clicked Join and nobody says that it's done, nobody knows by who that was. Then it's out for 15 minutes, and it counts for
  both of them.
- When you don't answer somebody for 3 days who gives what you ask, it's out until you list it again. That isn't a warning.

It's made so that you can't get around it, or use it against somebody else:

- Closing HiveHub, unlisting it or changing the price doesn't stop the clock. And it counts for every listing of the same sticker or the
  same beequip, also for a new one.
- A no to your own price always counts, also when the other one isn't there at that moment. The same goes for a yes that you stop.
- Who missed something is **away**, with a gray monitor, until they click something in HiveHub. Nothing has to be done in time then.
  So somebody who sleeps with a macro on only misses one question, and not twenty. It's the same while Inspect hive plays.
- As long as you're trading with somebody, you don't have to answer the others.
- 5 warnings only count when they are about at least 3 different people, or when you said no yourself. And two people who failed twice
  on one day can't try it again until tomorrow.
- A trade with the same person only ends a row once a month, because it can be your own second account.

Somebody who shouldn't be locked can go on after this, in the [Data Studio of the Market](#cloudflare) in the dashboard of Cloudflare:
`UPDATE sellers SET locked = 0 WHERE username = 'their_username'`.


## Cloudflare

The code in worker/ runs on Cloudflare. The app asks it everything, and shows it the key that it got when you logged in. Only that code can
get to what is there. The settings are in wrangler.jsonc.

**The accounts** are in a database (D1), and **the Market** is in a Durable Object, the `Switchboard`. That is a small program that there is
only one of, with a database inside. Everything that people do in the Market happens in there, one thing after the other, and each of those
happens completely or not at all. So two people can never do something at the same moment that doesn't go together, and every click is one
trip to there.

| Where | What is in it |
| --- | --- |
| The database hivehub-userdata | `people`: the number and names of who logged in, and what they collected. `logins`: which keys work |
| The Switchboard | `offers`: what people want to sell and to buy, and for how much. `sellers`: their number, names and rep, whether they are away, and until when they are locked. `trades`: who answered which of those, and every trade that is done. `faults`: by who a trade went wrong in the last month. `worth`: what every item is worth in Star Signs, from the trades. `changed`: the last changes of the offers, so that an app only gets what is different since the last time. `unlisted`: what somebody unlisted within 5 minutes after setting its price |

Every HiveHub that is open has a line to the Switchboard, and everything that is new comes over that one line at once: what happens with a
trade or with your own listings, that there is a new version, and what changes in the Market as long as you have that open. So nobody has
to ask again and again whether something is different. It also has the alarm for everything that has to be done in time. It sleeps when
there is nothing to do, so it costs almost nothing.

**The Market only comes to who has it open.** The first time that you open it, HiveHub gets everything, and that stays on your computer.
Every time after that it says which version it has, and then it only gets what is different since then. As long as you have it open,
every change comes at the moment that it happens, and so does who comes and goes. That stops within a minute after you closed it, so you
can look at another tab and come back without asking anything. Who never opens the Market never gets it, and as long as nobody has it
open, Cloudflare doesn't look up what is different either. It remembers the last 1000 changes. Who was away for longer gets everything
again, and who isn't logged in asks for the changes every minute, as long as the Market is open.

**What is there already isn't asked again.** Your own trades stay on your computer too. When HiveHub starts, it hears how many trades
you did, and when the newest of what you collected is from. So it only asks for those when they're different from what is here.

**Every click is two short trips**: one to the accounts, to see who you are and what you have, and one to the Switchboard. Both of those are
in the Netherlands, and `placement` in wrangler.jsonc makes the code run close to them. So for somebody far away only one trip is long.
What every click takes is in tests/line.test.mjs, so it can't become more without somebody seeing that. And it doesn't grow when there are
more trades and offers: only who gets the whole Market reads all of it.

**It forgets what nobody needs.** Once a day the keys go away that nobody used for 90 days, the offers of who wasn't here for two weeks, and
trades that came to nothing. When somebody didn't collect anything for a year and isn't logged in anywhere anymore, what they collected goes
away too. Their own computer still has that, and brings it back when they log in again.

What is the same for everybody stays at Cloudflare for some seconds (Workers Cache, `cache` in wrangler.jsonc): the offers for 10
seconds, and the graph of an item for a minute. So it doesn't have to do more when there are more players. After something
of your own the app asks with its key, and then it always gets a new answer. With `"enabled": false` it's all new again.

`npm run deploy` does all of this by itself, with your own login at Cloudflare. When your computer doesn't have that yet, a
page opens in your browser. It writes the address of the code in hivehub/cloud.json, so that the app knows where it is. Then it looks
whether the Market works there, and when it doesn't, nobody gets the new version.

New tables or columns for the accounts come in a new file, such as `migrations/userdata/0002_name.sql`, and for the Market in a new step in
worker/tables.js. Never change one that was deployed already, because those are only done once. The code always has to work with older
versions of the app too, because not everybody updates at the same moment.

To see what is in there, open the dashboard of Cloudflare. The accounts are at Storage & databases > D1. The Market is at Durable Objects >
hivehub_Switchboard > Data Studio, and there its name is `everybody`. Cloudflare also keeps how both of them were in the last 30 days, for
when something went wrong. Mistakes are at Workers & Pages > hivehub > Logs.


## What is where

| File | What it is |
| --- | --- |
| hivehub/window.py | The window: the tabs, the messages and Inspect hive |
| hivehub/theme.py | The colours and fonts, measured on the menus of the game |
| hivehub/widgets.py | Frames, buttons, tabs, counters and the red and blue messages, like in the game |
| hivehub/icons.py | The small pictures on the buttons |
| hivehub/account.py | Log in, and the head of your character, at the top right |
| hivehub/roblox.py | Asks Roblox who you are |
| hivehub/mine.py | What is really yours: the hive, beequips and stickers that Inspect hive found the last time |
| hivehub/gear.py | The same for the buffs that stay, what you wear, your vouchers, your badges and your stats |
| hivehub/cloud.py | Your account and the Market: brings something to Cloudflare, or gets it from there |
| hivehub/cloud.json | Where that is. `npm run deploy` makes this file |
| hivehub/safe.py | Locks the key of your account, so that only you can use it |
| hivehub/hive.py | Draws the hive and its combos |
| hivehub/side.py | What is next to the hive: a card, or a list to choose from |
| hivehub/level.py | Below that: the level of the hive, and how much honey a higher one costs |
| hivehub/cards.py | The card of a bee, with its bond and abilities, and of the beequip that it wears |
| hivehub/pickers.py | The lists of bees, mutations and beequips |
| hivehub/combos.py | Collectables > Hive combos: how a card of a combo looks |
| hivehub/shelf.py | A page with small icons, and next to them the card of the one that you clicked |
| hivehub/stickers.py | Collectables > Stickers, and which stickers you have |
| hivehub/beequips.py | Collectables > Beequips |
| hivehub/user.py | User: your own beequips and your Sticker Book |
| hivehub/profile.py | User > Account: your avatar, since when you're here, and what you sold and bought |
| hivehub/market.py | What is in the Market, with every change put on top of it and your own listings between it, and how a price looks |
| hivehub/listings.py | Market: the pages, and how a listing looks |
| hivehub/prices.py | The graph of the completed trades of an item |
| hivehub/selling.py | What you see when you make a new offer: what it is, and what you want or give for it |
| hivehub/wish.py | What a beequip needs to have, for who wants one or searches for one |
| hivehub/sheet.py | A card in the place of the small pictures: the one that you click grows into its card |
| hivehub/shop.py | Brings all of that, your account and your own things together |
| hivehub/trades.py | Buying and selling: what you see of that, clicking Join and going to the same server |
| hivehub/popup.py | The message about a trade on top of the game, and the list when there are more of them |
| hivehub/line.py | The line to Cloudflare, over which everything comes that is new |
| hivehub/servers.py | The servers of the game: an almost empty one, which one you're in, and whether you got in |
| hivehub/grid.py | Cards in straight rows with fast scrolling, and a page for them with a field to search in |
| hivehub/draw.py | Draws text and pictures like the game does |
| hivehub/fonts/ | The fonts, with their license |
| hivehub/bees.json | All bees: the hive bonus of a gifted one, and their abilities |
| hivehub/combos.json | All hive combos: name, bees and where those are, mutation, what they do and the reward |
| hivehub/beequips.json | All beequips: level, color, limit, who can wear it, and everything that it can roll |
| hivehub/stickers.json | All stickers in the order of the Index: what they give and where they're from |
| hivehub/pictures/bees/ | The bees on the hive and in the list to choose from |
| hivehub/pictures/models/ | The big picture on the card of a bee, and the one of when it's gifted |
| hivehub/pictures/faces/ | The small faces, such as who can wear a beequip. The macro also recognises bees with these |
| hivehub/pictures/beequips/ | The beequips |
| hivehub/pictures/digits.png | The digits of your honey, to check whether it was read right |
| hivehub/pictures/stickers/ | The pictures of the stickers. The macro also recognises them with these |
| hivehub/pictures/kinds/ | The icons on the card of a sticker: what kind it is |
| hivehub/pictures/combos/ | The icons of the hive combos |
| hivehub/pictures/rewards/ | The icons of the rewards, and the one for any Star Sign |
| hivehub/gear.json | The names of everything that you can wear and of the Character Stats, and all badges: what they give and what you need for them |
| hivehub/pictures/buffs/ | The buffs that stay. The macro also recognises them with these |
| hivehub/pictures/equipment/ | The round icons of what you can wear |
| hivehub/pictures/badges/ | The badges, each of them in its 5 ranks |
| hivehub/honey_tab.py | Character > Honey |
| hivehub/equipment.py | Character > Equipment |
| hivehub/honey.py | Reads your honey and keeps the readings |
| hivehub/overlay.py | What you see on top of the game while the macro runs |
| hivehub/facts.py | What the program knows about bees, mutations, beequips, hive combos, stickers and what you can wear |
| hivehub/runner.py | Plays the macro in the background |
| hivehub/macro.py | Checks the macro and runs it |
| hivehub/tools.py | Every word a macro can use |
| hivehub/reader.py | Reads text, faces and waxes from the screen |
| hivehub/comb.py | Finds the hive on the screen, and which slots are unlocked |
| hivehub/book.py | Recognises the stickers in the Sticker Book and in the Index |
| hivehub/hover.py | Finds the round icons next to the hotbar and the buffs that stay, and the letters of the text about an icon |
| hivehub/game.py | The Roblox window, keys and mouse |
| hivehub/recording.py | Pictures of only the Roblox window, without what is on top of it |
| hivehub/files.py | Where everything is that the program uses, and what it saves on your computer |
| hivehub/check.py | Tries whether a HiveHub.exe that was just made works |
| hivehub/update.py | Finds and installs a newer version |
| hivehub/web.py | Asks something on the internet. Only update.py, roblox.py, cloud.py and servers.py do that, and line.py has a line of its own |
| worker/ | The code that runs on Cloudflare: who you are, what is in your account, the Market and its rules, what items are worth, and new versions |
| migrations/ | The tables of the accounts. The ones of the Market are in worker/tables.js |
| wrangler.jsonc | The settings for Cloudflare |
| macros/ | The macro |
| build/ | Makes HiveHub.exe |
| scripts/release/ | The commands deploy and return, and the activity log |
| tests/ | What gets checked before a version is published |

What it remembers is in `%LOCALAPPDATA%\HiveHub`: your hive, what you collected, your honey, who you are, your trades, what was in
the Market the last time, and log.txt. None of that is in this repository. Pictures of the game are only in the memory, and gone as soon
as they were read.


## Bees

One bee and one ability in bees.json look like this. `bonus` is the hive bonus of a gifted one.

```json
"Rage": {"bonus": "+10% Bee Attack", "abilities": ["Rage", "Token Link"]}
"Rage": "Grants your bees +1 Attack 45s. Stacks up to 4 times."
```

In front of the name of an ability can be `Passive: ` or `Gifted Ability: `, like in the game. What it does is in the second
list, without those words. There `\n\n` starts a new part, and the words between two `*` are yellow. The texts are the ones of
the game itself (December 2026). How rare a bee is and its colour are in facts.py.


## Hive combos

One combo in combos.json looks like this. Leave `mutation` out when the bees don't need one.

```json
{"name": "Red Faction", "bees": ["Gifted Precise", "Gifted Riley", "Gifted Rad"], "at": [[0, 0], [0, -2], [1, -3]],
 "does": ["+1 Max Red Boost Stacks"], "reward": "Red Extract", "amount": 5}
```

`at` is the shape: where every bee is, counted from the first one, as columns to the right and half slots down.
Here Riley is right above Precise, and Rad is one column to the right and one and a half slots higher. The macro
needs that to know which bees belong together.

The icons are png files with the name of the combo or the reward, but without signs such as `'` and `!`. So
"Frog's Farewell" is `Frogs Farewell.png`. On the icons of the combos one bee is always 64 pixels high, so that
the bees are equally big on every card.


## Beequips

One beequip in beequips.json looks like this. `limit` is how many you can wear, `needs` is what the bee needs, and with
`beesmas` you can only get it during that event.

```json
{"name": "Thimble", "level": 3, "color": "Any", "limit": 3, "bees": [], "needs": "", "beesmas": false, "bonuses": [
  {"text": "+{}% Convert Amount", "roll": [1, 5], "chance": [100, 100], "wax": [1, 1], "times": 5, "odds": 37.0096},
  {"text": "[Hive Bonus] x{} Convert Rate", "wax": [0.01, 0.01], "times": 1, "odds": 0.074, "caustic": true}
]}
```

| For a bonus | What it is |
| --- | --- |
| `text` | What the game calls it, with `{}` at the place of the number |
| `one_of` | Which abilities it can be, when there is more than one |
| `roll` | The lowest and highest that it can roll. Left out when it only comes from wax |
| `chance` | The chance that it has it, in percents. For a few the game takes a random one between two numbers |
| `wax` | What one wax point adds to it, the lowest and highest |
| `times` | How many wax points can go to it |
| `odds` | The chance that a wax point goes to it, in percents |
| `caustic` | Only a Caustic Wax can add to it |

The cards in Collectables only show what it can roll, and the icon of a Caustic Wax behind what you can't get without one. The
chances and odds are for a beequip without stars. A Soft Wax gives 1 wax point, a Hard Wax 2 and a Caustic Wax 4.
These numbers come from the [Bee Swarm Simulator Wiki](https://bee-swarm-simulator.fandom.com/wiki/Beequip) (CC BY-SA).


## Stickers

One sticker in stickers.json looks like this. `kind` can also be Hive Skin, Cub Skin or Voucher. The ones of Beesmas
and the ones that you can't get anymore also have an `event`: Beesmas or Limited.

```json
{"name": "Shy Brown Bear", "kind": "Sticker", "boost": "+0.25% Bee Ability Pollen", "reward": "5 Royal Jellies",
 "from": ["Completing 123 Brown Bear Quests", "Sticker Printer (Gold Egg)"]}
```

Its picture is `Shy Brown Bear.png`, with nothing behind it. With a new sticker in the list and its picture in the
folder, the macro knows it too. These facts come from the
[Bee Swarm Simulator Wiki](https://bee-swarm-simulator.fandom.com/wiki/Sticker) (CC BY-SA).


## Equipment

What is in this tab comes from your own game. So when the game gets something new to wear, a new badge or a new stat, it shows that too.
The names in gear.json are to put it in the right place, and to repair a letter that was misread.

Of a badge, only its name, your rank and how far you are come from your game. What it gives at every rank and what you need for that is the
same for everybody, so that is in gear.json. A new badge needs a line there. These facts come from the
[Bee Swarm Simulator Wiki](https://bee-swarm-simulator.fandom.com/wiki/Badges) (CC BY-SA).

The pictures are png files with the name that is on the page. When there is none, it shows the first letters of that name.

| Of what | Where |
| --- | --- |
| The round icon of something that you wear, with its ring: `Demon Mask.png`. An amulet that looks the same in every tier only needs `Moon Amulet.png` | hivehub/pictures/equipment/ |
| A badge in each of its ranks, from `Honey Cadet.png` to `Honey Grandmaster.png` | hivehub/pictures/badges/ |
| The whole square of a buff that stays: `Tabby Love.png` | hivehub/pictures/buffs/ |

For other files, such as webp, `python build/make_pictures.py <folder>` makes them as big as they have to be. In that folder are the
folders equipment, badges and buffs, with files that already have the right name. The vouchers use their pictures of the Sticker Book.


## The level of the hive

The level of a hive is the average of all its bees. At the bottom right of the tab Hive is how much honey it costs to get that to the next
whole number, and with the + you see it for a higher one. This is how hivehub/level.py counts that:

- Every bee has the bond that Inspect hive found. When you put a bee in the hive yourself or change its level, it starts at the beginning
  of that level.
- Every treat goes to the bee that needs the least for its next level, because that is the cheapest way.
- A treat costs 10,000 honey and gives 10 bond. Only the first hundred that you ever buy are cheaper.
- **Bond From Treats** makes that more bond. It's 100%, and a gifted Puppy Bee, some beequips and an amulet add something to it. So when you
  take that bee out of the hive, you see what that costs. When your Character Stats say that it's more, it's what those say.

How much bond a bee needs for every level is in facts.py. That comes from the
[Bee Swarm Simulator Wiki](https://bee-swarm-simulator.fandom.com/wiki/Bond) (CC BY-SA).


## The macro

`macros/Read my hive.txt` looks like Python, but only has the words from tools.py. It can press keys, move the
mouse and look at the Roblox window, and nothing else. It can't save pictures.

Before it starts, HiveHub makes Roblox full screen with F11. When that doesn't work, it asks you to do that and waits for it.
The game comes closer to a hive with fewer slots, and every screen has another size. So the macro first looks where the hive is
and how big, by the golden edges around the bees. It also measures how long the game takes to show something, and waits longer
when that is slow.

It only looks at the Roblox window itself, so it doesn't see what is on top of the game, such as the overlay of Discord. Windows
has that for programs that record a window. When it doesn't work on a computer, the macro looks at the screen, and then nothing can
be on top of the game. log.txt says which of the two it was. Windows 10 shows a yellow line around the game as long as the macro
looks at it. The macro does use your real mouse, so a window that catches the clicks can still get in the way.

It goes over the hive once. Pointing at a bee shows its name, level, star, mutation, beequip and combo, and a click on it
shows its bond. What didn't work is done once more. After that it reads the Sticker Book and the Index. The green
checks in the Index say what is in your Sticker Stack. It also does that when something went wrong with the hive.

Then come the beequips that no bee wears. In your Beequip Case it clicks on the icon of each of them, reads it and closes it with
the red X. In the Beequip Storage it does the same, and it walks there as the last thing. When one of those two doesn't work out, you
keep what was there before.

Everything for the tab Equipment comes in between, at moments that cost almost no time:

- The Badge Menu is right after the Beequip Case. When Grid View is on, the macro turns that off, because only then it says the name of a
  badge, your rank and how far you are. In the end it's on again. It never clicks on anything else there. The game puts a text in front of
  the badges where the mouse is, so the mouse is only there to scroll. All your ranks together have to be as many as the game says at the
  top, and how much of a bar is green shows whether the number on it was misread.
- What you wear and your vouchers are the round icons at the right of the hotbar. Your hive has to be closed for the walk to the storage,
  and then those are there. The mouse goes to each of them, and the game says what it is. The buffs that stay are in the top left corner,
  and those come back a moment after your hive closes.
- For the walk it needs your speed, and that is at the end of the settings tab. So it goes through all Character Stats on the way there.

It reads those pictures while your character walks. What wasn't complete is done once more at the end. You can see the game through the
Badge Menu and the settings tab, and that moves. So there the macro only compares the rows, to know how far it scrolled.

That storage is straight across from the sixth hive, the last one at the left. So your character goes along the hives to that one,
and then straight back until the game says that E opens it. The chest is behind that place, so it can't run past it. On the way it
counts the hives by what the game says at each of them. A free hive says nothing, so it also reads your speed all the time and
keeps track of how far it walked. When you already had a hive before you clicked Inspect hive, the macro doesn't know which one that
is. Then your character starts again in front of it, goes straight back, and from there to the left.
