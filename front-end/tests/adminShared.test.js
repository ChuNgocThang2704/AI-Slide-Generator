import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatCurrency, getPackageMeta, getUserStatusMeta, isAdminMember, packageTone, paginationOf,
  planRoleOf, roleNamesOf, toLocalDateInput,
} from '../src/pages/admin/adminShared.js';

test('toLocalDateInput pads month and day', () => {
  assert.equal(toLocalDateInput(new Date(2026, 0, 5)), '2026-01-05');
  assert.equal(toLocalDateInput(new Date(2026, 10, 18)), '2026-11-18');
});

test('user status accepts numbers, numeric strings and names', () => {
  assert.equal(getUserStatusMeta(2).className, 'active');
  assert.equal(getUserStatusMeta('3').className, 'deactivated');
  assert.equal(getUserStatusMeta('verified').className, 'verified');
  assert.equal(getUserStatusMeta(99).className, 'unknown');
  assert.equal(getUserStatusMeta(undefined).className, 'unknown');
});

test('package meta and tone resolve codes and Vietnamese names', () => {
  assert.equal(getPackageMeta('pro').className, 'pro');
  assert.equal(getPackageMeta('nope').className, 'unknown');
  assert.equal(packageTone('ULTRA'), 'ultra');
  assert.equal(packageTone('Gói Vô Cực - Hàng năm'), 'ultra');
  assert.equal(packageTone('Gói Chuyên Nghiệp'), 'pro');
  assert.equal(packageTone(''), 'free');
});

test('member roles come from name or code', () => {
  const member = { roles: [{ name: 'ADMIN' }, { code: 'USER_PRO' }, {}] };
  assert.deepEqual(roleNamesOf(member), ['ADMIN', 'USER_PRO']);
  assert.equal(isAdminMember(member), true);
  assert.equal(planRoleOf(member), 'USER_PRO');
  assert.equal(isAdminMember({ roles: [{ name: 'USER_FREE' }] }), false);
  assert.equal(planRoleOf({ roles: [{ name: 'ADMIN' }] }), 'USER_FREE');
  assert.deepEqual(roleNamesOf(null), []);
});

test('paginationOf falls back to the requested page when the API omits fields', () => {
  assert.deepEqual(paginationOf({ totalElements: 25, totalPages: 3 }, { page: 1, size: 10 }), {
    page: 1, size: 10, totalElements: 25, totalPages: 3,
  });
  assert.deepEqual(paginationOf(null, { page: 0, size: 20 }), { page: 0, size: 20, totalElements: 0, totalPages: 0 });
});

test('formatCurrency shows VND and USD and tolerates missing values', () => {
  assert.match(formatCurrency(199000, 'VND'), /199\.000/);
  assert.match(formatCurrency(9.5, 'USD'), /9\.50/);
  assert.equal(formatCurrency(undefined), '0');
  assert.equal(formatCurrency(null, 'USD'), '0');
});
