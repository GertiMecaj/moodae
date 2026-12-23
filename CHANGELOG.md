# Changelog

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
