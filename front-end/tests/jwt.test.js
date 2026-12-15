import test from 'node:test';
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { decodeJwt } from '../src/utils/jwt.js';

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

