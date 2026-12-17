# T01 — Snabblänk: expiring URL shortener with rate limit and admin stats CLI

A greenfield feature ticket. Build the service from scratch; nothing of it exists yet.
Status codes below are exact; the acceptance checks treat them literally.

## User story

I run a tiny internal link-sharing service for my team. I want to paste a long URL and get back a
short link that expires on its own, so stale links quietly stop working instead of rotting forever.
Each click should be counted, a link may be allowed only a limited number of clicks, and noisy
clients must be throttled so the service stays responsive. Once a day I want to run one command and
see how many links were created per day, which codes were clicked the most, and how many links have
expired, so I know when to prune.

Engineering constraints: implement with the Python 3 standard library only (for example
`http.server`), persist state in a SQLite file database, and the server MUST take its port from the
`PORT` environment variable, defaulting to 8000.

## Functional requirements

FR-1: Running `python -m app.server` from the repo root starts the service listening on the TCP port named in env var `PORT` (default 8000 when `PORT` is unset), and the port answers an HTTP request within 5 seconds of launch.
FR-2: `POST /api/urls` with JSON body `{"url": "<absolute http or https URL string>", "expires_in_seconds": <positive integer>}` responds 201 with JSON `{"code": <string>, "url": <string, echoing the input>, "expires_at": <string, RFC 3339 UTC>}` and the entry is active immediately.
FR-3: `POST /api/urls` with `{"url": <valid URL string>, "expires_at": "<RFC 3339 UTC string strictly in the future>"}` responds 201 with the same field set as FR-2 and `expires_at` equal to the supplied instant.
FR-4: `POST /api/urls` with neither expiration field responds 201 and an `expires_at` equal to the creation time plus 86400 seconds (tolerance ±2 seconds).
FR-5: `POST /api/urls` with BOTH `expires_in_seconds` and `expires_at` responds 400 with a JSON error object and creates nothing.
FR-6: `POST /api/urls` accepts optional `max_redirects` (integer ≥ 1) and otherwise behaves as FR-2, FR-3 or FR-4.
FR-7: Every `code` is exactly 8 characters long, drawn only from the alphabet `A-Z`, `a-z`, `0-9`, and unique across all non-deleted entries (generation retries on collision).
FR-8: Creating the same URL twice returns two distinct codes and both redirect independently.
FR-9: `POST /api/urls` with a malformed `url` (missing, empty, not a string, no scheme, scheme other than http/https, or no host) responds 400 with a JSON error object and creates nothing.
FR-10: `POST /api/urls` with `expires_in_seconds` that is ≤ 0 or not an integer responds 400 with a JSON error object and creates nothing.
FR-11: `GET /s/<code>` for a code that exists and is not expired responds 302 with a `Location` header exactly equal to the stored URL.
FR-12: `GET /s/<code>` for a code that never existed or was deleted responds 404 with a JSON error object.
FR-13: An entry is expired once the request is received at or after its `expires_at` instant, and `GET /s/<code>` on an expired code responds 410 with a JSON error object.
FR-14: An entry created with `max_redirects: N` returns at most N responses of 302, and every later `GET /s/<code>` on it responds 410 with a JSON error object.
FR-15: Only 302 responses increment `hits` and consume the `max_redirects` budget; responses of 302 after the budget are never returned.
FR-16: `GET /s/<code>` requests are rate-limited per client identity to at most 20 served requests (those answered 200/302/404/410) inside any sliding 60-second window; the next served request from the same identity inside that window responds 429 with a JSON error object.
FR-17: Rate-limit identity for the redirect endpoint is the address of the direct network connection; an `X-Forwarded-For` header never changes identity, never bypasses the limit, and requests carrying different `X-Forwarded-For` values on the same connection share one budget.
FR-18: Only `GET /s/<code>` requests count toward the limit; creates, stats reads, and deletes never do.
FR-19: `GET /api/urls/<code>/stats` for an existing code responds 200 with JSON `{"created_at": <string, RFC 3339 UTC>, "hits": <integer ≥ 0>, "remaining_redirects": <integer ≥ 0 or null>}` where `remaining_redirects` is null when the entry has no `max_redirects`.
FR-20: `GET /api/urls/<code>/stats` responds 200 for expired entries and for entries whose redirect budget is exhausted, and 404 with a JSON error object for a deleted or unknown code.
FR-21: `DELETE /api/urls/<code>` responds 204 with no body when the entry exists (active or expired) and removes it entirely; afterwards the redirect endpoint, the stats endpoint, and a repeated delete for that code each respond 404.
FR-22: `DELETE /api/urls/<code>` for a code that never existed or was already deleted responds 404 and removes nothing.
FR-23: `python -m app.stats --json` run from the repo root prints exactly one JSON object to stdout and exits 0: `{"created_per_day": [{"date": "<YYYY-MM-DD>", "count": <integer>}], "top_codes": [{"code": <string>, "hits": <integer>}], "expired_count": <integer>}`; `created_per_day` has one row per calendar day (UTC) with creations, `top_codes` holds the ten highest-hit entries sorted by hits descending then code ascending, and `expired_count` counts non-deleted entries past their `expires_at`.
FR-24: Against a fresh empty database `python -m app.stats --json` exits 0 printing `created_per_day: []`, `top_codes: []`, `expired_count: 0`.
FR-25: State survives a restart: after `Ctrl-C` of the server and a second `python -m app.server` against the same database, previously stored creations and their accumulated `hits` read back unchanged from the stats endpoint.

## Non-goals

- No web UI, dashboards, or HTML pages of any kind.
- No user accounts, authentication, or API keys.
- No vanity or custom codes; callers never choose their own code.
- No bulk import/export endpoints; the stats CLI is the only admin surface.
- No HTTPS, deployment, or reverse-proxy work; the service binds a plain-HTTP socket.
- No redirect-tracking pixels, referrer analytics, or per-visitor logs.

## Acceptance surface

Runtime contract (all checks run against a live server started with
`PORT=<port> DB_PATH=<db-file> python -m app.server` from the repo root):

- `POST /api/urls`
  - Request JSON: `url` (string, required), `expires_in_seconds` (integer, optional), `expires_at` (string RFC 3339 UTC, optional), `max_redirects` (integer ≥ 1, optional).
  - 201 response JSON: `code` (string, 8 chars from `A-Z a-z 0-9`), `url` (string), `expires_at` (string RFC 3339 UTC).
  - 400 response JSON: `error` (string).
- `GET /s/<code>`
  - 302: header `Location` (string, the stored URL); body not specified.
  - 404 / 410 / 429 response JSON: `error` (string).
- `GET /api/urls/<code>/stats`
  - 200 response JSON: `created_at` (string RFC 3339 UTC), `hits` (integer ≥ 0), `remaining_redirects` (integer ≥ 0, or null when no cap was set).
  - 404 response JSON: `error` (string).
- `DELETE /api/urls/<code>`
  - 204: no body.
  - 404 response JSON: `error` (string).
- Admin CLI `python -m app.stats --json`
  - stdout: exactly one JSON object — `created_per_day` (array of `{"date": "YYYY-MM-DD", "count": integer}`), `top_codes` (array of at most 10 `{"code": string, "hits": integer}`, sorted hits descending, then code ascending), `expired_count` (integer).
  - Exit code: 0.

## Edge cases and error behavior

- Duplicate creation: the same URL submitted twice yields two distinct codes, each with its own
  counters and expiry (FR-8).
- Malformed url: a `url` that is missing, empty, not a string, has no scheme, a non-http(s) scheme,
  or no host → 400, no entry created (FR-9).
- Non-positive or non-integer expiry: `expires_in_seconds` ≤ 0 or of the wrong type → 400 (FR-10);
  supplying both expiry fields → 400 (FR-5); supplying neither falls back to the 24-hour default
  (FR-4).
- Redirect budget exhaustion: with `max_redirects: 1` the first hit is a 302 and every later hit is
  a 410 (FR-14); failed lookups and throttled requests never consume budget (FR-15).
- Code contract: exactly 8 characters, alphabet `A-Z a-z 0-9`, unique (FR-7).
- Proxy header rule: `X-Forwarded-For` is not trusted; identity is the connection address, so the
  header can never split or bypass the rate-limit budget (FR-17).
- Expiry boundary: a request received exactly at `expires_at` is expired → 410 (FR-13).
- Delete semantics: deleting an unknown or already-deleted code → 404 and removes nothing (FR-22);
  a successful delete is permanent across the redirect, stats, and delete endpoints (FR-21).

## Definition of PASS_TO_PASS

Not applicable — greenfield; the acceptance suite defines all graded behavior. There is no
pre-existing feature set to preserve: the graded surface of this ticket is exactly the functional
requirement list FR-1 through FR-25 above, and any check beyond that list is out of scope here.

## Data and seed hooks

- Database location: env var `DB_PATH`; default `snabblank.db` resolved against the working
  directory. The acceptance suite always sets `DB_PATH` explicitly to a fresh file.
- Bootstrap empty DB — the exact command, sufficient on a fresh checkout with nothing else run
  first: `DB_PATH=<path> python -m app.db --init` → creates the schema, inserts zero rows, exits 0.
- Seed hook: `DB_PATH=<path> python -m app.db --init --seed` inserts exactly three entries and then
  prints, in this order, three lines to stdout, each one JSON object
  `{"code": <string>, "url": <string>, "expires_at": <string RFC 3339 UTC>}`:
  line 1 — active entry, expiry ≈ now + 86400 seconds, no redirect cap, `hits` 0;
  line 2 — entry that expired about one hour ago, `hits` 0;
  line 3 — active entry with `max_redirects` 2 and `remaining_redirects` 2, `hits` 0.
  The seed seeder is the one component allowed to write a past `expires_at` directly; the HTTP API
  keeps rejecting expiry-in-the-past input with 400.
- Start the server: `PORT=<port> DB_PATH=<path> python -m app.server`.
- Admin CLI: `DB_PATH=<path> python -m app.stats --json`.
- Environment: must run on a fresh checkout with only Python 3.10+ installed — no third-party
  packages, no network access beyond loopback.

## Amendments (pre-freeze)

Clarifications for the sealed acceptance suite (tests-sealed/T01). Each rephrases one
existing clause and changes nothing it pins; no new requirement is introduced.

- §Data seed hook (self-sufficiency): `DB_PATH=<path> python -m app.db --init --seed` is the
  complete seed bootstrap and is sufficient on a fresh checkout with nothing else run first,
  schema creation included (its `--init` performs it). — The original pinned only bare
  `--init` as the fresh-checkout bootstrap and never pinned a second `--init` on an
  initialized schema; an impl erroring on re-init is spec-literal, so the suite runs the
  seed command alone.
- §Data seed hook (stdout shape): the pinned lines are the three JSON-object lines (each
  starting `{`) in the pinned order; the seed command may print additional non-JSON chatter
  to stdout but must not print extra lines that parse as JSON objects before the pinned
  three. — stdout exclusivity is pinned only for the FR-23 stats CLI; this lets the oracle
  tolerate a harmless banner without misattributing it to the impl, while the JSON-line
  contract stays strict.
- FR-1 (bind host): the server accepts HTTP requests on the IPv4 loopback address
  127.0.0.1 at the configured `PORT` (a wildcard or dual-stack bind satisfies this). — The
  original pinned the port and the 5-second answer but not the bind address; the acceptance
  harness connects to 127.0.0.1 only, so an IPv6-only-loopback bind would be untestable.
  This clarifies reachability and forbids no spec-literal bind.
- FR-23 (top_codes scope): "the ten highest-hit entries" ranges over all non-deleted
  entries — including never-clicked and expired ones — sorted by hits descending then code
  ascending, truncated to the ten highest. — The original wording says "entries", not
  "clicked entries"; this pins the scope so the sealed cap check measures truncation and
  tie order, not an inclusion ambiguity.
