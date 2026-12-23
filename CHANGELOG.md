# Changelog

## 0.6.2

- Qualifying confirmed classic-reaction rolls get the standard 💖 immediately, without waiting for a pre-added heart.
- Character lookups, unverified messages, owned characters, and button-only claims remain excluded from automatic reactions.
- Revalidate the latest character and ownership state before sending a queued reaction; no duplicate attempts.
- Offline regression tests verify direct-heart fallback and cancellation.

## 0.6.1

- Distinguishes character lookup messages from rolls using direct reference/interaction metadata and unambiguous recent command context.
- Adds Message type to the Characters table; lookups never trigger claim attempts or misleading waiting-for-heart states.
- Marks unverified character data and confirmed rolls without a visible heart explicitly instead of assuming they are claimable.
- Preserves lookup classification across later message/reaction updates. Stores only command category and message ID for context.

## 0.6.0

- Optional hourly rolling schedule: first batch immediately, then one batch each 60 minutes from the first start.
- Displays batch number, progress and countdown in Setup and Characters.
- Locks batch settings while active; stops on disconnect, error or user cancellation.
- Never makes up expired hourly slots after a long suspension. Test mode simulates without sending.

## 0.5.0

- Selected-channel REST polling checks every second plus request latency; all-channel scanning remains at two seconds per request.
- Removed fixed extra one-second reaction cooldown, replacing it with a bounded serial claim worker that starts immediately.
- Report local detection-to-response latency; stop queued work when the monitor disconnects or a rate-limit/auth error occurs.
- Increased desktop event processing cadence without changing server authentication.

## 0.4.0

- Separate full-height Characters, Setup & rolling, and Activity tabs.
- Record detected character messages whether or not they qualify for a claim, including owned characters and unknown kakera values.
- Show detailed visible metadata: series, rank, wishes, ownership, source channel, claim method, and decision.
- Update rows in place, handle multi-character embeds without ambiguous claims, and allow inspection of the original Discord message.
- Broader parser with additional offline regression tests.

## 0.3.1

- Restored the original server-list GET request construction and stable app identifier.
- Added sanitized, specific diagnostics for server-list loading and channel-list errors.
- Improved response validation; distinguish an empty server list from a malformed response.
- Regression tests cover DNS, TLS, timeout, rejected credentials, rate limits, non-JSON responses and normal server loading. Live connectivity is still unverified.

## 0.3.0

- Added explicit REST polling for all text channels or a selected Mudae channel.
- Detects fresh Mudae messages and reaction changes without a Gateway session; ignores pre-start and expired messages.
- Live roll and claim actions require readability of the relevant channel.
- Stops on authorization and rate-limit failures; skips unreadable channels in all-channel mode.
- Kept experimental Gateway mode with its authentication diagnostics. REST connectivity remains live-unverified.

## 0.2.0

- Added an explicit auto-roller channel selector, command selection, configurable count and delay, and finite batch progress.
- Dry-run batches never send commands; live batches require connected monitoring.
- Stop a batch on a disconnect, send failure, cancellation or completion, without retrying.
- Clarified Gateway 4003/4004 errors; personal account connection remains unsupported and unverified.
- Added offline tests for batch control and outbound request construction.

## 0.1.0

- Local roll detection with a configurable kakera threshold and public wish matching.
- Single-server selection; monitors accessible channels in that server.
- Manual wishlist, test mode, and activity feed.
- Experimental emoji-reaction path; unsupported personal-account connectivity has not been live-verified.
- GitHub Desktop pull-based updates, dependency synchronization, and credential exclusions.
