// Vercel routing middleware: files and API reads go to the backend behind ngrok. A free ngrok domain
// answers a browser's plain GET (an <img>, a download link) with its warning page; the header below
// skips it, and a rewrite cannot add a request header, so these reads are fetched here instead.
// Writes (POST, PUT, DELETE) carry the header from the app itself and go through the rewrites.
const BACKEND = 'https://frail-dissuade-step.ngrok-free.dev';
// Google sends the browser back here (GOOGLE_REDIRECT_URL). It is the app's own page (GoogleCallback),
// which then posts the code to the backend, so it is served from index.html (see vercel.json).
const GOOGLE_CALLBACK = '/api/v1/auth/google/redirect';

export const config = {
  matcher: ['/api/:path*', '/outputs/:path*', '/ai-slide-generator-docs/:path*'],
};

export default async function middleware(request) {
  if (request.method !== 'GET' && request.method !== 'HEAD') return undefined;
  const url = new URL(request.url);
  if (url.pathname === GOOGLE_CALLBACK) return undefined;
  const headers = new Headers(request.headers);
  headers.set('ngrok-skip-browser-warning', '1');
  headers.delete('host');
  // File links are signed for this site's host; nginx checks the signature against it.
  headers.set('x-signed-host', url.host);
  return fetch(`${BACKEND}${url.pathname}${url.search}`, {
    method: request.method,
    headers,
    redirect: 'manual',
  });
}
