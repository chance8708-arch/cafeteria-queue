// A new public address for the existing Python product and shared queue.
// Staff authentication and storage remain on the existing application server.
export const UPSTREAM_ORIGIN = 'https://cafeteria-queue-shermukhan.paddedstar6.chatgpt.site';
export const config = {path: '/*'};

function error(message, status) {
  return new Response(JSON.stringify({error: message}), {
    status,
    headers: {'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store'}
  });
}

export function makeProxy(fetchUpstream) {
  return async function proxy(request) {
    const publicUrl = new URL(request.url);
    const writes = request.method !== 'GET' && request.method !== 'HEAD';
    if (writes && (request.method !== 'POST' || !publicUrl.pathname.startsWith('/api/'))) {
      return error('This request is not allowed.', 405);
    }
    // Validate BEFORE translating the Origin for the existing server.
    // Otherwise the proxy could hide a cross-site request from its CSRF check.
    if (writes && request.headers.get('Origin') !== publicUrl.origin) {
      return error('This request is not allowed.', 403);
    }

    const target = new URL(UPSTREAM_ORIGIN);
    // Assign the pathname, rather than resolving it as a URL: even a path
    // beginning with // must never select another upstream host.
    target.pathname = publicUrl.pathname;
    target.search = publicUrl.search;
    const headers = new Headers();
    for (const name of ['accept', 'accept-language', 'content-type', 'x-cafeteria-request', 'if-none-match', 'if-modified-since', 'range']) {
      const value = request.headers.get(name);
      if (value !== null) headers.set(name, value);
    }
    headers.set('Accept-Encoding', 'identity');
    if (writes) headers.set('Origin', UPSTREAM_ORIGIN);
    const staffCookie = (request.headers.get('Cookie') || '').split(';')
      .map(value => value.trim()).find(value => value.startsWith('cafeteria_staff='));
    if (staffCookie) headers.set('Cookie', staffCookie);

    try {
      const upstream = await fetchUpstream(new Request(target, {
        method: request.method, headers, redirect: 'manual',
        ...(writes ? {body: request.body, duplex: 'half'} : {})
      }));
      const responseHeaders = new Headers(upstream.headers);
      // Fetch can decode a response body. Do not retain stale transport headers.
      for (const name of ['content-length', 'content-encoding', 'connection', 'transfer-encoding']) {
        responseHeaders.delete(name);
      }
      const location = responseHeaders.get('Location');
      if (location) {
        const destination = new URL(location, target);
        if (destination.origin === UPSTREAM_ORIGIN) {
          responseHeaders.set('Location', publicUrl.origin + destination.pathname + destination.search + destination.hash);
        }
      }
      if (publicUrl.pathname.startsWith('/api/')) {
        responseHeaders.set('Cache-Control', 'no-store');
        responseHeaders.set('CDN-Cache-Control', 'no-store');
      }
      return new Response(request.method === 'HEAD' ? null : upstream.body, {
        status: upstream.status, statusText: upstream.statusText, headers: responseHeaders
      });
    } catch {
      return error('The queue is temporarily unavailable. Please try again.', 503);
    }
  };
}

export default makeProxy(fetch);
