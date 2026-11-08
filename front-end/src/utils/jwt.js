// Decode the payload of a JWT without verifying its signature.
// Only for steering the UI: the backend verifies every token it receives,
// so nothing here is a security boundary.

const base64UrlToBytes = (value) => {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=');
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
};

export function decodeJwt(token) {
  if (typeof token !== 'string') return null;
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  try {
    return JSON.parse(new TextDecoder().decode(base64UrlToBytes(parts[1])));
  } catch {
    return null;
  }
}

// A token without a numeric `exp` claim is treated as not expired: the backend decides.
export function isTokenExpired(token, now = Date.now()) {
  const exp = decodeJwt(token)?.exp;
  return typeof exp === 'number' ? exp * 1000 <= now : false;
}
