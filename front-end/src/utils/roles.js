import { decodeJwt } from './jwt.js';

// The backend writes the `scope` claim as roles with the ROLE_ prefix followed by the role's permissions,
// e.g. "ROLE_ADMIN PACKAGE_MANAGE ROLE_MANAGE STATISTIC_VIEW USER_MANAGE". Only the prefixed entries are roles.
const ROLE_PREFIX = 'ROLE_';

// ROLE_MANAGE is a permission whose name happens to start with the role prefix, so known permissions are skipped.
const PERMISSIONS = new Set(['USER_MANAGE', 'ROLE_MANAGE', 'PACKAGE_MANAGE', 'STATISTIC_VIEW']);

export const ADMIN_ROLE = 'ADMIN';

export function getRolesFromToken(token) {
  const scope = decodeJwt(token)?.scope;
  if (typeof scope !== 'string') return [];
  return scope
    .split(/\s+/)
    .filter((entry) => entry.startsWith(ROLE_PREFIX) && !PERMISSIONS.has(entry))
    .map((role) => role.slice(ROLE_PREFIX.length));
}

export const hasRole = (token, role) => getRolesFromToken(token).includes(role);

// UI-only check: the signature is not verified here, the backend enforces access.
export const isAdmin = (token) => hasRole(token, ADMIN_ROLE);

// Where a user lands right after signing in: admins start in the admin area.
export const homePathFor = (token) => (isAdmin(token) ? '/admin' : '/dashboard');
