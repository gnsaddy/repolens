# Security headers on every page again

### Fixed
- The web container sent no Content-Security-Policy, X-Frame-Options, HSTS or other security headers on the app's pages and assets. nginx drops a server block's `add_header` lines inside any `location` that adds a header of its own, and the `Cache-Control` lines on `/` and `/assets/` did that. The headers now live in one file, `frontend/security-headers.conf`, included in the server block and again in every location that adds a header. A test fails if a location adds a header without it.

### Security
- The Content-Security-Policy is what keeps the sign-in token in the browser's local storage out of reach of injected scripts (see SECURITY.md). It is now sent on every page and asset, as SECURITY.md already said.

### Upgrade notes
- Rebuild or pull the web image. If you copy `frontend/nginx.conf` into your own nginx, copy `frontend/security-headers.conf` to `/etc/nginx/snippets/` too (or change the `include` path).
