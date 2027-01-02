/*
 * Who somebody is at Roblox. When you log in there, Roblox gives the app a letter about you (an ID token) with its signature
 * under it. The app passes that on, and this checks it. So nobody can say that they are somebody else.
 */
const ROBLOX = 'https://apis.roblox.com/oauth/';
const CLIENT = '4006148853030684007'; // the number of HiveHub at Roblox, like in hivehub/roblox.py
const HOUR = 3600 * 1000;
const MINUTE = 60 * 1000;

/** The public key that Roblox had in December 2026, for when it doesn't give them now. Everybody can see it. */
const KEY = {
  kid: 'CVX552-syhxcUFuno6KRrkQxPuymya4PVYhuglwxg78',
  kty: 'EC',
  crv: 'P-256',
  x: 'v01chCct4VkIDxOJ5FnEekc9NqIz_LK_J7RXH2umxIg',
  y: 'on_4FdCDwXz8P94hmZcW6XDOgBY_FgkEu3vEH-Idl58',
};
let known = new Map([[KEY.kid, KEY]]);
let looked = 0; // when it asked Roblox for them, as long as this copy of the Worker lives

/** The key with this name. Roblox can change them, so it looks again after an hour, and for one that it doesn't know. */
async function keyNamed(name) {
  const old = Date.now() - looked;
  if (old > HOUR || (!known.has(name) && old > MINUTE)) {
    const answer = await fetch(`${ROBLOX}v1/certs`).catch((problem) => ({ status: problem.message }));
    if (answer.ok) {
      known = new Map((await answer.json()).keys.map((key) => [key.kid, key]));
      looked = Date.now();
    } else if (known.has(name)) {
      console.warn(`Roblox didn't give its keys (${answer.status}), so it's the one from before`);
    } else {
      throw new Error(`Roblox didn't give its keys (${answer.status})`);
    }
  }
  return known.get(name);
}

const bytes = (text) =>
  Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), (letter) => letter.charCodeAt(0));
const read = (text) => JSON.parse(new TextDecoder().decode(bytes(text)));

/** Your names at Roblox. They're in the letter, and otherwise they're on your page there, which everybody can see. */
async function namesOf(id, said) {
  if (said.preferred_username) return { username: said.preferred_username, name: said.name || said.preferred_username };
  const answer = await fetch(`https://users.roblox.com/v1/users/${id}`);
  if (!answer.ok) throw new Error(`Roblox didn't say who ${id} is (${answer.status})`);
  const found = await answer.json();
  return { username: found.name, name: found.displayName || found.name };
}

/** Gives { id, username, name }, or { wrong } with what is wrong with the letter. */
export async function whoIs(token) {
  const parts = String(token).split('.');
  let head, said, signature;
  try {
    [head, said, signature] = [read(parts[0]), read(parts[1]), bytes(parts[2])];
  } catch {
    return { wrong: 'form' };
  }
  if (parts.length !== 3 || head?.alg !== 'ES256') return { wrong: 'form' };
  const key = await keyNamed(head.kid);
  if (!key) return { wrong: 'key' };
  const real = await crypto.subtle.verify(
    { name: 'ECDSA', hash: 'SHA-256' },
    await crypto.subtle.importKey('jwk', { kty: key.kty, crv: key.crv, x: key.x, y: key.y }, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']),
    signature,
    new TextEncoder().encode(`${parts[0]}.${parts[1]}`),
  );
  if (!real) return { wrong: 'signature' };
  if (said.iss !== ROBLOX) return { wrong: 'sender' };
  if (![said.aud].flat().includes(CLIENT)) return { wrong: 'not for HiveHub' };
  if (!(said.exp * 1000 > Date.now())) return { wrong: 'too old' };
  const id = Number(said.sub);
  if (!Number.isSafeInteger(id) || id < 1) return { wrong: 'number' };
  return { id, ...(await namesOf(id, said)) };
}
