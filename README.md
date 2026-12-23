# Mudae Watch 0.6.2 — local desktop prototype

This experimental Windows-friendly Python app monitors one selected Discord server for messages from Mudae (official bot ID 432610292342587392). It checks a strict greater-than kakera threshold (500 by default), publicly displayed wishlist indicators for any player, and an optional local character list.

## Important limitations

- Discord disallows automating normal user accounts outside its official bot/OAuth API; using a personal token may lead to account termination. Friends' consent does not override Discord's policy. A personal token is a powerful credential; do not share it, send it to ChatGPT, or save it in code. This prototype accepts it only in local memory and sends it to Discord's own endpoints. It never stores it or transmits it to another service. It does not retrieve tokens from the Discord client.
- Personal-account automation is unsupported. Discord may refuse server listing, message reads, gateway login, sending or reactions. This build has not been live-tested with an account. No authentication bypass or automatic request retries are implemented.
- By default it does not send any reactions. Turn off Test mode only if you accept the risks.
- It reacts to matching rolls with an existing heart, or adds the standard 💖 immediately when command provenance identifies a roll in classic reaction mode. A button-only roll remains manual. It doesn't try to bypass claim restrictions.
- It cannot see hidden/private wishlists; wishes must be visible in the same Mudae message or be entered into the local list. The parser recognizes common English wish phrases and kakera emoji/text formats. Unfamiliar variants can be missed. A successful HTTP reaction does not prove that a character was claimed.
- It monitors recent activity in one chosen server, not earlier messages, DMs, or any other servers. It does not collect rewards in Mudae beyond the selected character reaction.
- It stops on risky auth/rate-limit failures, and never automatically retries a failed reaction.

## Windows setup

1. In GitHub Desktop choose **File → Clone repository → URL**, enter `https://github.com/GertiMecaj/moodae.git`, then clone it to a local folder.
2. Install Python 3.10+ from https://www.python.org/downloads/ if you do not have it.
3. Double-click Start_Windows.bat. The first run creates a local virtual environment; each subsequent run checks the cloned dependency list.
4. Enter your own credential only in the app's masked token field. Click Load servers.
5. Select a server. Modify the threshold and optional wishlist, then Start monitoring.
6. Use Test mode while friends roll characters to check the parser. It will show qualifying rolls and simulated heart-reaction decisions in Activity. The toggle requires confirmation before any live reaction is possible.
7. Stop or close the app to disconnect. Nothing is persisted.

macOS/Linux: run python3 -m venv .venv, then .venv/bin/python -m pip install -r requirements.txt, and .venv/bin/python app.py. Tkinter must be available.

## Character table

The **Characters** tab now shows every recognized Mudae character message received while monitoring, independently of the claim threshold or wish filter. Roll command progress and system events are in the separate **Activity** tab. The character rows show names, series, kakera, public wishes, ownership, channel, decisions, claim and like ranks, and visible claim controls.

- Double-click a row or select **View details** for all detected metadata and visible message text. Use Open Discord message to inspect the original.
- Missing or hidden values are shown as unknown/not shown rather than guessed. The parser understands common English Mudae embed formats, both value-before and value-after kakera symbols, and labeled fields.
- Reactions and other updates refresh each existing row; multiple character embeds produce separate rows without an ambiguous automatic claim.
- The Message type column distinguishes **Roll**, **Lookup**, and **Unverified** when provenance or a visible claim control establishes the type. Check-character messages (such as `$im`) can still display information, but they are excluded from auto-claim even if a heart is added. An unverified character without a claim control is displayed without an alert. A confirmed roll without a visible heart receives the standard 💖 directly in classic reaction mode, without waiting for Mudae to add it. Button-only and unverified messages remain manual or excluded. In REST polling, the app briefly correlates nearby command category and message ID, without retaining unrelated messages or their contents. Ambiguous command sequences are not guessed.
- The newest 1,000 detected characters are kept locally in memory for the current app session. This is not a database or a historical dump of every character in Mudae.
- Actual message delivery and new/future embed variants may still be missed, and the REST polling limit and monitoring scope still apply. Live Discord testing is not performed during development.

## Troubleshooting server loading

Version 0.3.1 restores the original read-only GET request construction and stable application identifier used by 0.1. A failed Load servers action now displays a sanitized reason (HTTP status, DNS, timeout, TLS verification, invalid response format, or invalid credential characters) instead of a generic failure. The output does not contain the credential or raw response bodies.

If loading still fails, record only that error message. This request is independent of the selected monitor mode. A successful live server load still depends on Discord accepting the credential and the network reaching its service.

## Monitor connection

Version 0.3 adds an authenticated REST option for users who cannot establish the unsupported personal-account Gateway session.

- **REST — all text channels:** scans readable text channels in the chosen server, one request every two seconds. Inaccessible channels are skipped. On a large or busy server, a full scanning cycle can be longer than Mudae's claim window, and messages deeper than the latest 25 in a channel can be missed.
- **REST — selected Mudae channel:** click **Load channels** in the Auto roller section, choose the Mudae text channel, then select this connection mode. This is faster: one sequential read request per second, plus network latency. Recommended for rolling and claiming from a dedicated channel.
- **Gateway — experimental:** original message-event listener. A 4003 disconnect means Gateway authentication failed or the session was invalidated. Do not assume the REST option fixes the Gateway itself.
- REST ignores messages predating monitoring and ones more than 30 seconds old to avoid stale claims. It notices recent reaction/claim updates in subsequent snapshots.
- A 401 or 429 response stops the monitor; no automatic retries. With REST a live roller requires a successful read of the chosen roll channel. If the REST API refuses access, use a fresh credential that belongs to you or switch to an official bot-based design. Never share credentials.
- No live Discord access was tested while developing this change.

## Faster reaction handling

Version 0.6.2 submits a qualifying confirmed roll immediately to a bounded serial worker, adding 💖 if Mudae has not supplied a heart yet, without the old one-second artificial cooldown. A successful HTTP reaction reports elapsed milliseconds from **local detection** to the response, not from the moment Mudae posted the character. It does not prove the claim succeeded.

- Select **REST — selected Mudae channel** for a one-second polling interval. All-channel scanning stays at two seconds per request.
- Start monitoring, and turn Test mode off only after confirming the risks. Either a visible heart or confirmed roll provenance is required; button-only claims remain manual. For classic reaction mode, Moodae can add the standard heart itself.
- Up to four reaction jobs can be active/queued; duplicate messages, stale queued jobs, and any job cancelled by a mode change/disconnect are not retried. A 401/403/429 response stops the connection.
- Instantaneous claims cannot be guaranteed: REST polling, Mudae's timing/claim restrictions, another player's reaction, and network latency still affect results.

## Auto roller

- Select a server, click **Load channels**, and explicitly select the Mudae text channel.
- Choose a text roll command (default `$wa`), roll count (default 10), and delay (default 3 seconds; 2–60 seconds supported).
- Keep **Test mode** checked to simulate the batch without sending anything. To send real commands, uncheck Test mode, connect monitoring successfully, and confirm the batch.
- Click **Start rolling** to run a finite batch and **Stop rolling** to interrupt it. For hourly rolling, first enable **Repeat every hour until stopped**. The first batch begins immediately, and subsequent batches start at 60-minute intervals anchored to that initial start time. The Characters tab and Setup tab show the countdown. The app must remain open and live monitoring must remain connected. It stops on disconnect, send failure or cancellation, and skips missed slots after a long suspension rather than catching up. No automatic retries.
- Count refers to commands sent per batch, not Mudae-confirmed rolls. The hourly schedule is not automatically aligned to Mudae's server reset minute. Mudae's own cooldowns and available rolls still apply; the app does not bypass them or automatically detect the number remaining.
- If the Gateway status says `4003 — session not authenticated`, select one of the REST monitor modes and test read access. Live rolling remains disabled until the selected channel can be monitored.

## Install updates with GitHub Desktop

1. Stop monitoring and close the application.
2. Open GitHub Desktop and select the `moodae` repository and the `main` branch.
3. Click **Fetch origin**, then **Pull origin** when updates are available.
4. From that same cloned directory, run `Start_Windows.bat` again.

The launcher runs directly from the clone, so no separate ZIP download or file copying is needed. The Git repository contains source and tests only. Your token must stay on your device: enter it only into the local app and never create or commit a token file.

## Testing

Run python -m unittest to test the offline parsing, monitoring and batch roller logic. The test fixtures are synthetic.

This is source code, not a compiled Windows installer. It has no Discord support guarantee and has not been tested against live Discord messages.
