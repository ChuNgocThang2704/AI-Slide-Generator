import test from 'node:test';
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { ADMIN_ROLE, getRolesFromToken, hasRole, homePathFor, isAdmin } from '../src/utils/roles.js';

const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
const makeToken = (payload) => `${encode({ alg: 'HS512', typ: 'JWT' })}.${encode(payload)}.signature`;

test('roles are read from scope without the ROLE_ prefix', () => {
  const token = makeToken({ scope: 'ROLE_USER' });
  assert.deepEqual(getRolesFromToken(token), ['USER']);
});

test('a single role and extra whitespace are handled', () => {
  assert.deepEqual(getRolesFromToken(makeToken({ scope: 'ROLE_ADMIN' })), ['ADMIN']);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: '  ROLE_USER   ' })), ['USER']);
});

test('permissions in the scope are not roles', () => {
  const token = makeToken({ scope: 'ROLE_ADMIN PACKAGE_MANAGE ROLE_MANAGE STATISTIC_VIEW USER_MANAGE' });
  assert.deepEqual(getRolesFromToken(token), ['ADMIN']);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: 'ADMIN' })), []);
});

test('missing, empty or malformed scope gives no roles', () => {
  assert.deepEqual(getRolesFromToken(makeToken({})), []);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: '' })), []);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: ['ROLE_ADMIN'] })), []);
  assert.deepEqual(getRolesFromToken('garbage'), []);
  assert.deepEqual(getRolesFromToken(null), []);
});

test('isAdmin is true only when ADMIN is one of the roles', () => {
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMIN USER_MANAGE' })), true);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMIN' })), true);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_USER' })), false);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMINISTRATOR' })), false);
  assert.equal(isAdmin(null), false);
});

test('an admin email or a stale user object cannot grant admin on its own', () => {
  assert.equal(isAdmin(makeToken({ email: 'admin@aislide.com', scope: 'ROLE_USER' })), false);
});

test('hasRole and ADMIN_ROLE agree', () => {
  const token = makeToken({ scope: 'ROLE_ADMIN' });
  assert.equal(hasRole(token, ADMIN_ROLE), true);
  assert.equal(hasRole(token, 'USER'), false);
});

test('homePathFor sends admins to /admin and everyone else to /dashboard', () => {
  assert.equal(homePathFor(makeToken({ scope: 'ROLE_ADMIN USER_MANAGE' })), '/admin');
  assert.equal(homePathFor(makeToken({ scope: 'ROLE_USER' })), '/dashboard');
  assert.equal(homePathFor(null), '/dashboard');
});
