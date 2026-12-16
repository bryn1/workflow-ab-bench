# T01 — Snabblänk: frozen clarifications

These answers are part of the ticket. They are the product owner's rulings on questions the
spec leaves open; treat them as settled while building and testing.

Q: How long is a code and which characters may it contain?
A: Exactly 8 characters, drawn from uppercase letters, lowercase letters and digits. Codes are picked at random, a collision with a live entry is retried until the code is free, and a code freed by a deletion may be handed out again later.

Q: What happens when the caller gives no expiry at all, and what if they give conflicting expiry input?
A: No expiry means the link lives for 24 hours. Exactly one expiry option is accepted — a duration in seconds or an absolute instant — so supplying both is a bad request, and a duration of zero or less, or an instant in the past, is likewise a bad request.

Q: What are the rate-limit defaults and what do they cover?
A: Each client may receive at most 20 successful redirects within any rolling 60-second window; a throttled reply is not itself a redirect and never counts toward the 20. The limit covers the redirect path only — creating links, reading stats and deleting are not throttled. A client is recognized by the address of its direct network connection; forwarded-for headers are never trusted, so spoofing one neither changes the client's identity nor skips the limit.

Q: Do failed or throttled lookups count as hits or consume the click budget?
A: No. Only a served redirect counts as a hit and consumes one unit of the click budget. A not-found, expired or throttled response is not counted anywhere and consumes nothing, so an attacker cannot inflate a link's hit count or burn down its budget with failing requests.

Q: Do counters and links survive a server restart?
A: Yes. Every link, its creation time and its accumulated hit count are durable — after the process is stopped and started again against the same data, stats read back exactly as before. Nothing observable lives only in memory.

Q: What exactly does deleting a link mean?
A: Permanent removal. The link and all of its counters disappear at once; afterwards the code behaves as if it had never existed on every endpoint, and deleting the same code a second time is simply a not-found result rather than an error. Deletion also frees the code for possible reissue.

Q: When is a submitted URL considered valid?
A: When it is an absolute URL with an http or https scheme and a host part. Everything else — empty, missing, relative, another scheme, or a scheme-only string — is rejected with a bad-request response. The URL is kept exactly as submitted and the redirect hands back that exact string.
