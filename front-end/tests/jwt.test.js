import test from 'node:test';
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { decodeJwt, isTokenExpired } from '../src/utils/jwt.js';

const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
const makeToken = (payload) => `${encode({ alg: 'HS512', typ: 'JWT' })}.${encode(payload)}.signature`;

test('decodeJwt reads the payload of a well formed token', () => {
  const token = makeToken({ sub: 'u1', email: 'a@b.c', scope: 'ROLE_ADMIN' });
  assert.deepEqual(decodeJwt(token), { sub: 'u1', email: 'a@b.c', scope: 'ROLE_ADMIN' });
});

test('decodeJwt keeps non-ASCII characters intact', () => {
  assert.equal(decodeJwt(makeToken({ name: 'Chu Ngọc Thắng' })).name, 'Chu Ngọc Thắng');
});

test('decodeJwt returns null for anything that is not a JWT', () => {
  assert.equal(decodeJwt(null), null);
  assert.equal(decodeJwt(undefined), null);
  assert.equal(decodeJwt(''), null);
  assert.equal(decodeJwt('not-a-token'), null);
  assert.equal(decodeJwt('a.b'), null);
  assert.equal(decodeJwt('a.%%%.c'), null);
  assert.equal(decodeJwt(`a.${Buffer.from('not json').toString('base64url')}.c`), null);
});

test('isTokenExpired compares exp (seconds) with the clock', () => {
  const now = Date.UTC(2026, 0, 1);
  assert.equal(isTokenExpired(makeToken({ exp: now / 1000 - 1 }), now), true);
  assert.equal(isTokenExpired(makeToken({ exp: now / 1000 + 60 }), now), false);
});

test('isTokenExpired leaves the decision to the backend when exp is missing', () => {
  assert.equal(isTokenExpired(makeToken({ sub: 'u1' })), false);
  assert.equal(isTokenExpired('garbage'), false);
});
