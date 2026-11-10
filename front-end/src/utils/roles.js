import { decodeJwt } from './jwt.js';

// The backend writes roles into the `scope` claim as "ROLE_ADMIN ROLE_USER_FREE".
const ROLE_PREFIX = 'ROLE_';

export const ADMIN_ROLE = 'ADMIN';

export function getRolesFromToken(token) {
  const scope = decodeJwt(token)?.scope;
  if (typeof scope !== 'string') return [];
  return scope
    .split(/\s+/)
    .filter(Boolean)
    .map((role) => (role.startsWith(ROLE_PREFIX) ? role.slice(ROLE_PREFIX.length) : role));
}

export const hasRole = (token, role) => getRolesFromToken(token).includes(role);

// UI-only check: the signature is not verified here, the backend enforces access.
export const isAdmin = (token) => hasRole(token, ADMIN_ROLE);

// Where a user lands right after signing in: admins start in the admin area.
export const homePathFor = (token) => (isAdmin(token) ? '/admin' : '/dashboard');
