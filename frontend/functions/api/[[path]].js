export async function onRequest({ request, env }) {
  if (!env.RENDER_ORIGIN) return new Response('API unavailable', { status: 503 });
  const upstream = new URL(env.RENDER_ORIGIN);
  if (upstream.protocol !== 'https:' || !upstream.hostname.endsWith('.onrender.com')) {
    return new Response('API unavailable', { status: 503 });
  }
  const incoming = new URL(request.url);
  upstream.pathname = incoming.pathname;
  upstream.search = incoming.search;
  const headers = new Headers(request.headers);
  headers.delete('host');
  return fetch(upstream, { method: request.method, headers, body: request.body, redirect: 'manual' });
}
