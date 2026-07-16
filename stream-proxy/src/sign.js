import { createHmac, timingSafeEqual } from 'node:crypto';

export function signPlay(secret, id, exp) {
  return createHmac('sha256', secret).update(`${id}:${exp}`).digest('hex');
}

export function verifyPlay(secret, id, exp, sig) {
  if (!id || !exp || !sig) return false;
  const expNum = Number(exp);
  if (!Number.isFinite(expNum) || expNum * 1000 < Date.now()) return false;
  const expected = signPlay(secret, id, String(expNum));
  try {
    const a = Buffer.from(expected, 'hex');
    const b = Buffer.from(String(sig), 'hex');
    if (a.length !== b.length) return false;
    return timingSafeEqual(a, b);
  } catch {
    return false;
  }
}
