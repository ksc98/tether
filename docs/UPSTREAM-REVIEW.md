# Upstream review log

Every rebase of this fork onto `zackb/tether` gets an entry here: what
upstream added, whether it was read, what was found, and the verdict. The
point is that nothing lands in the fork unread, and that a later decision to
send something upstream, or to drop something of ours in favour of theirs,
starts from a written record instead of a re-read.

Verdicts: **absorb** (take as is), **absorb, with fix** (take it, fork carries
a fix noted below and meant for upstream), **keep ours** (upstream's version is
not taken, reason given).

## 2026-12-29 — `4331175` → `da04203` (32 commits, 20 non-merge, 65 files)

Absorb v0.3.12 and the 19 commits after the tag. Reviewed the core and
daemon changes, especially clipboard forwarding, the Bluetooth supervisors
and the overlap with the fork’s LE-only mode. All 19 fork commits remain.
The Apple source tree is identical to the pre-rebase tree.

- `6092ace` ignores selections marked by password managers. `b02880f` and
  `3a5462f` accept another computer’s clipboard without forwarding it
  again. Keep the fork’s image timestamp alongside the new relay rule.
  `aaa42f2` catches accidental string arguments to local event broadcasts.
- `5fc0729` reconnects after truncated ANCS replies. `4a56d51` and
  `47bc256` back off absent phones until a link returns. `07cabb2` retries
  hands-free separately. The fork still controls which profiles are enabled.
- `903711d` recovers unreadable message text from matching notifications.
  `affa254` retries camera loopback discovery on the first frame.
- Audio changes cover Flatpak phone routing, AirPods handoff, notification
  retries, local calls, device names containing colons and pactl locales.
  Hardware behavior remains unverified.

Conflicts were limited to the image protocol paragraph and translation
headers. The template and all 15 catalogs passed their checks. All 792
desktop tests passed, including the live X11 cases rerun under Xvfb.

## 2026-12-21: `42f9c44` → `4331175` (30 commits, 16 non-merge, 85 files)

Upstream v0.3.11: mostly Bluetooth reconnect fixes, a Bluetooth-only mode and
log rotation. All 11 fork commits applied without a conflict and unchanged
(`git range-diff` reads `=` for each). No fork commit was dropped.

Read, the `src/core` and `src/daemon` hunks unless noted:

- `5277614` (ANCS solicitation at 20 ms for 30 s, then 760 ms);
- `b3c6e64` (solicit again when LE is up without a live ANCS subscription);
- `61e700d` (pairing always starts connect-first; `auth_strategy` leaves the
  config);
- `dd08a8d`, `e63b0cf` (status and a popup when messages stall);
- `1ef95fe`, `e1ff4b0` (one obexd connection per profile, dropped sessions
  reopened);
- `2ab0dcd` (`lan_scope: off`), without the CLI, GTK and TUI halves;
- `e0bbb07` (a line that is not JSON gets no answer);
- `03e4a48` (log rotation, less personal data in the log), in `main.cpp`,
  `net.cpp`, `tcp_server.cpp`, `file_transfer.cpp` and `connection.cpp`;
- `2d5277b` (iOS: TLS identity recovered after a locked relaunch), most of the
  diff; `60e7b7a` (Xcode project settings).

Skimmed by title and diffstat: `df3e7cb` (GTK window size), `ea0f6b5` (browser
extension OTP boxes), `668a185` and `4208fbd` (version bumps), translations.

Verdict for all: **absorb**. Where they meet the fork:

- **Message and contact switches (layer 5)**: `obex_unanswered()` treats a held
  profile as not wanted, so `messages_enabled` / `contacts_enabled` = false do
  not raise the new "iPhone messages are not arriving" popup.
- **Clipboard with the app closed**: with `lan_scope` off the doorbell service
  is not published either. The default stays `trusted`.
- **First start deletes the old log**: `maintain_log()` unlinks a `tetherd.log`
  that group or others can read, which every log from before this version is.
  Copy it first if its history matters. Later logs rotate at 5 MB to
  `tetherd.log.1`.

Not covered by upstream: a failed Classic connect still writes
`PreferredBearer=bredr`, and only a settled Classic link hands it back to `le`.

Tests, at the top of the branch only: release preset, `ctest`, 768 tests, all
pass; 4 `X11ClipboardLive.*` skip without `TETHER_TEST_X11_DISPLAY`. The
headless and dialog tests ran serially, the rest with `-j12`.

## 2026-12-15: `303c37a` → `42f9c44` (19 commits, 14 non-merge, 106 files)

Upstream v0.3.10: five refactors that split the daemon's biggest files, a
headless test suite, and six fixes. No fork commit was dropped. Eight fork
commits applied unchanged; two had their daemon code moved into the split
files (below).

Read, because they touch what the fork touches:

- `ceeac08` (split `net.cpp`, commands dispatched from a table), in the
  resulting files where the fork's code lands rather than as a diff:
  `net_internal.hpp`, the TLS handlers in `tcp_server.cpp` (`send_json`,
  `send_clipboard`, `handle_message`) and the Unix-socket table in
  `unix_commands.cpp` (`reply_with`, `clipboard_get`, `clipboard_send`);
- `3eec1bd` (an offer with no MIME types could abort the daemon), in full;
- `f1bdae7` (tetherd started before the user session), the `wayland.cpp`
  half in full;
- `b178592` (invalid UTF-8 replaced when writing JSON), the `net.cpp`,
  `net.hpp`, `tcp_server.cpp`, `unix_commands.cpp` and `connection.cpp`
  hunks.

Seen only where the fork's lines sat: `c947951` (split `connection.cpp`),
into which the `messages_enabled` / `contacts_enabled` holds merged without
a conflict, in `ConnectionManager::start_locked`. Skimmed by title and
diffstat: `40a611e` (headless tests), `aa30e42` (shared helpers), `4094b04`
(CLI option table), `57dd85e` (the daemon's startup list), `341d481` (group
messages against wall-clock time), `cd1ad47` (CLI errors on a dead daemon,
contacts lock), `96f54f2` (LE diagnostics), the regenerated pot and the
version bump. None of them touches the clipboard protocol, the speed test
or the ANCS match.

Tests, at the top of `kyle` only (the layers were not built one by one):
release preset, `ctest`, 749 tests, all pass serially, three of them the
fork's; 4 `X11ClipboardLive.*` skip without `TETHER_TEST_X11_DISPLAY`. A
first run with `-j16`, while another build loaded the machine, failed 9
`HeadlessRuntime.*` / `DialogRejection.*` tests with "daemon did not start";
cause not isolated, and they pass serially. No pristine upstream build was
compared this time. iOS: `kyle`'s `apple/` tree is the same as before the
rebase (upstream changed nothing there), so the app build is unaffected and
was not rerun. Nothing was tried on the phone.

### `ceeac08` split `net.cpp`, dispatch from a table — absorb, fork ported

- **`changed_at` (layer 1)**: `clipboard_image_messages` keeps its
  `changed_at` argument in `net.cpp`. The shared text reply,
  `clipboard_content_reply()`, now returns the JSON object, is declared in
  `net_internal.hpp`, and is answered with `reply_with` in
  `unix_commands.cpp` and `send_json` in `tcp_server.cpp`'s
  `send_clipboard`, which also passes `changed_at` to the image reply.
  `net.cpp` now includes `wayland.hpp` for `g_wayland`.
- **Speed test (layer 4)**: the `speed_test` branch of the old TLS
  `if`-chain is now a `speed_test()` handler in `tcp_server.cpp`, dispatched
  from `handle_message` after the file-transfer commands. Same replies,
  written with `send_json`.

### `c947951` split `connection.cpp` — absorb

The fork's two config holds sit where they did, beside the other settings
read from the config at start.

### `b178592` invalid UTF-8 replaced in JSON — absorb

`reply_with` and the TLS `send_json` now write through `dump_lossy`, so the
fork's `clipboard_get` reply, which carries clipboard text, is covered with
no change of its own.

### `3eec1bd` clipboard offers without MIME types — absorb

One `PendingOffer` map replaces two maps that could fall out of step. The
callback into `attach_clipboard()`, where the `changed_at` stamp sits, is
unchanged.

### `f1bdae7` tetherd before the user session — absorb

`WaylandContext` retries X11 when the compositor is up but XWayland is not,
probes X sockets before `XOpenDisplay`, and reads mutter's `XAUTHORITY`
cookie. The clipboard cache and its callback are unchanged, so `changed_at`
behaves as before on either backend.

## 2026-12-12: `434292a` → `303c37a` (60 commits, 37 non-merge, 121 files)

Rebased onto upstream v0.3.9 plus 30 commits, up to #403, then restacked
into the layers in [FORK.md](FORK.md#branches-and-layers), dropping every
fork feature upstream now covers. Fork commits are named by their `kyle` sha
from before the rebase. Commits added during the rebase (on `rebase-0.3.9`,
`5180532`) are folded into the layers or dropped with their feature.

Read in full, because they touch what the fork touches:

- the Bluetooth background work: `811ebb1` (clipboard text over GATT), then
  `57a4e7f` (the doorbell and the outbox, which replace it), `97e1508` (iOS
  Background Delivery: `Background/BackgroundDelivery.swift`,
  `ReceivedFiles`, `ShareSender.receiveQueuedFiles`), `b589764` (StopNotify)
  and `8410034` (the app's own notifications not mirrored);
- `7d82626` (share to several hosts, `HostEndpointStore`);
- the clipboard fixes `e767320` (the fork's own zackb/tether#374),
  `ac829dc`, `2da979b`, `f473ae4`, and `1f0fc53` (abrupt disconnects, the
  `noteSynced` echo guard);
- `909636d` (clients ask systemd before spawning tetherd);
- from `1a9835b` (native macOS client): `Platform/Pasteboard.swift`,
  `Platform/ViewCompat.swift`, the view model's clipboard paths (`Sender`,
  `noteSynced`, `recordRemoteClipboard`, `ClipboardEntry.peer`),
  `ClipboardView.swift`, and the target's `SUPPORTED_PLATFORMS`.

Seen only where they conflicted with the fork: the AirPods refactor
`e5671c3` (`main.cpp`) and the settings cleanup `17eaecf`. Skimmed by title
and diffstat: nix (`2b3a96e`, `7ce10a8`), WSL and firewall docs,
CONTRIBUTING, missed-message announcements (`3fccb11`, `bb3e478`,
`d190615`), muted-app controls, `tether --send-file` in the background, the
MAP icon, GNOME Files, the v4l2 webcam, the ANCS replay fix, i18n, version
bumps, the Xcode project fix and `611df3e`. None of them touches the
clipboard or the Shortcuts actions.

Tests, per layer: release preset, `ctest`, 723 tests, all pass at each
layer that touches `src/` or `test/` (changed-at, speed test, the top), with
4 `X11ClipboardLive.*` skipped without `TETHER_TEST_X11_DISPLAY`. A pristine
`303c37a` build on the same machine passes its 722; the difference is the
fork's `ClipboardImageTest.StartCarriesChangedAtWhenGiven`. iOS:
`ios-sideload.yml` (the IPA and the macOS compile job) passes on every layer
with `apple/` changes, each built with the workflow cherry-picked on. No new
warnings in the files the layers change; the 25 isolation warnings in
`ClipboardIntents.swift` are the same as before. Nothing was tried on the
phone.

### Dropped: upstream covers it

- **Bluetooth clipboard push**, replaced by upstream's doorbell and opt-in
  Background Delivery (`57a4e7f`, `97e1508`). Upstream's path, read in the
  code: a desktop copy (with automatic sharing on) or `tether share` rings
  `{"k":"clip"}` on tetherd's LAN-info service; the app, holding an LE
  connection as a central, posts "Clipboard from <host> / Tap to copy"
  unless it is already connected in front; the tap opens the app, which
  sends `clipboard_get` over mTLS (after `hello`, so an image comes back as
  an image) and writes the reply to the pasteboard. That replaces the fork's
  notification-tap delivery. Dropped: the daemon's GATT writer
  (`clipboard_gatt.*`, `BluezMonitor::invoke_async`, the `main.cpp` and
  `net.cpp` hooks: `46257f6`, `d16d73d`, `58715d0`, `e3bff47`, `8e3d672`,
  `5da97da`, `d83209c`), the app's characteristic server, service, Settings
  section and trace (`3d5c61b`, `fd3ea2f`, `34f65ca`, `8e9234c`, `e748907`,
  `e61bcde`, `3a1082d`, the Bluetooth half of `0e922cc`), the
  `bluetooth-peripheral` background mode, the notification-delegate sharing
  and the Wi-Fi/Bluetooth dedupe added during this rebase, and the docs
  (`docs/BLUETOOTH-CLIPBOARD.md`, the README paragraph). What has no upstream
  equivalent and went with it: Sync Clipboard's fallback to the last
  Bluetooth copy when the desktop is out of Wi-Fi reach (it now needs Wi-Fi);
  the text preview in the notification (upstream's says "Tap to copy"); and
  a tap that wrote the copy without Wi-Fi (upstream's tap fetches over
  Wi-Fi).
- **The fork's own history store and entry type** (`80a1cd3`), against
  upstream's history (`1a9835b`, `ac829dc`, `f473ae4`): an in-memory list of
  50 `ClipboardEntry` with images and newest-entry dedupe, shown in a
  Clipboard tab only while connected. Upstream's entries and dedupe are kept;
  what upstream lacks is rebuilt on them in the `clipboard-history` layer:
  the list moves to `ClipboardHistory` so the Shortcuts actions record into
  it, it is kept across launches (reading the old store's `index.json` and
  image files, so an existing history carries over), repeats move to the
  top, the caps are 200 entries and 40 images, and the tab gets search,
  swipe to delete, Clear, the Share/Send context menu, and shows the history
  while disconnected. Nothing of the history feature is lost.
- `34604d4` daemon: copying an image clears the cached text. It is
  zackb/tether#374, merged upstream as `e767320`, line for line.
- `230e278` daemon: `clipboard_get` answers empty while an image is on the
  clipboard. `e767320` clears the text cache on an image copy, so the text is
  already empty; the shared `clipboard_content_reply()` (`50d447c`) returns
  the cached text as is.
- `0cdcc44` ios: one Bluetooth usage description. Upstream's `97e1508`
  rewrote the key to cover discovery and background clipboard and files.

Checked and kept, nothing upstream does the same (grepped `303c37a`):
`changed_at` and the shared `clipboard_get` reply, the Shortcuts actions and
`ShareSender.fetchClipboard` (upstream's `fetchClipboard(from:)` is the view
model's tap handler, not a background fetch), the speed test, the App Group
fallback for the sideload, and the ANCS match for the sideload's bundle id
(`8410034` matches `net.jeedup.Tether` exactly; the sideload runs as
`XTL-<id>.net.jeedup.Tether`). The `#if os(iOS)` guard that `1a9835b`'s Mac
client needs now wraps only the Shortcuts actions, in their layer.

### `1a9835b` native macOS client — absorb

The Tether target builds for macOS from the same sources. The Shortcuts
actions use UIKit and sit behind `#if os(iOS)`; the history and the
Clipboard tab build for both. The CI workflow gained a macOS compile job that cannot fail
the run, so `just ios-install` (newest successful run) still finds the IPA.

### `7d82626` share to several hosts — absorb

Endpoints are kept per fingerprint in `HostEndpointStore`. The fork's
`ShareSender.fetchClipboard` (the actions) calls upstream's
`connect(to: nil)`, so the actions follow the Share Extension's default
target. `HostEndpointStore` defaults to `CertificateManager.sharedDefaults`,
for the sideload build without the App Group.

### `909636d` ask systemd before spawning — absorb

No effect on `just install`, which restarts the user unit when it is enabled.

### Other conflicts resolved

- `wayland.cpp`: upstream's text-cache clear and the fork's `changed_at`
  stamp both kept in `copy_image_to_clipboard`. `2da979b`'s early return on
  an empty selection sits before the stamp, so a wlroots re-offer does not
  move `changed_at`.
- `TetherMessage.swift`: upstream's `clipboardContent`/`fileStatus`
  constructors kept beside the fork's speed-test ones.

## 2026-12-03: `9088422` → `434292a` (194 commits, 120 non-merge, 183 files)

Rebased as `kyle-rebase-0.3.8`. The fork's previous base, `9088422`
(v0.2.40), came from an October rebase that got no entry here; this entry
covers everything from there to upstream v0.3.8 plus #371.

Read, because they touch what the fork touches:

- in full: `f10fe09` (clipboard auto-share, zackb/tether#308, `src/`),
  `68a217d` (#311), and upstream's unmerged `feat/ble-ios-sync` (#336
  doorbell spike: `docs/BG_CLIPBOARD_PLAN.md` and the `ShareSender` spike);
- the `src/` side of `ed889f3` (trusted networks, #357): `net_trust.hpp`, the
  TCP accept gate in `net.cpp`, per-interface mDNS in `discovery.cpp`, the
  trusted-interface filter in `lan_info.cpp`, the dial gate in `main.cpp`;
- `9e530a7` (X11 clipboard backend, #337) as far as it meets the fork:
  `x11_clipboard.hpp`, and `wayland.cpp`, where both backends now share
  `attach_clipboard()`;
- Bluetooth discovery (#313) as it stands on `upstream/main`, not commit by
  commit: `BluetoothDiscovery.swift`, the `LanInfoService` wiring in
  `main.cpp`, and the 2026-11-05 entries in `docs/BLUETOOTH.md`;
- `AppearancePreference.swift` from `8381b0a` (#304).

Not opened: the trusted-network follow-ups `addb639`, `ef38f24` (#357) and
`774fa13` (#366), by title UI, container and default-route changes; the
`po/` halves of every commit. The rest (ANCS, camera, contacts, GTK, i18n,
packaging, flatpak, nix) was skimmed by title and diffstat: none of it
touches the clipboard, the intents or the GATT client.

Tests: release preset, `ctest`, 704 tests, all pass; 4 `X11ClipboardLive.*`
skip without `TETHER_TEST_X11_DISPLAY`. A pristine `upstream/main` build on
the same machine passes its 703 (the fork adds
`ClipboardImageTest.StartCarriesChangedAtWhenGiven`). The 7 environmental
failures of the 2026-09-22 entry (debug preset) did not occur in either
run.

### Superseded: fork commit dropped

- `76f6fc1` ios: remember the daemon's listening port on sessions it
  dialled. Upstream's `68a217d` (#311) does the same in the same line
  (`isInbound ? 5134 : endpoint.port`). Dropped, and the
  `intent-endpoint-port` branch with it.

Nothing else the fork carries exists upstream. Checked by grep on
`upstream/main`: no App Intents, no `changed_at`, no GATT clipboard,
`clipboard_get` still returns the stale text to a session without
`clipboard_image`, and no speed test.

### `9e530a7` X11 clipboard backend — absorb

`WaylandContext` falls back to an X11 `ClipboardManager` (XFixes, INCR) when
there is no Wayland data-control. The change callback moved into a shared
`attach_clipboard()`. Conflict with the fork's `changed_at` stamp, which sat
in the old Wayland-only callback; the stamp is now set in
`attach_clipboard()`, under the cache lock, so X11 and XWayland changes carry
`changed_at` as well.

### `f10fe09` clipboard auto-share setting — absorb, fork adjusted

Off means a desktop copy is not pushed; `tether share` (`clipboard_send`)
pushes on demand. The gate sits at the top of the Wayland text callback, where
the fork's Bluetooth write also hangs, so the write followed it with no
change. Two fork paths bypassed it, fixed in `d83209c`: a local
`clipboard_set` (`tether copy`) wrote to the phone regardless, now only while
auto-share is on; and `tether share` did not write to Bluetooth at all, now it
does, so on-demand sharing reaches a backgrounded phone. The second half is
new fork behaviour, not a merge, and has not been tried on the phone.

### Trusted networks (`ed889f3` and follow-ups) — absorb, open question

tetherd publishes mDNS and accepts TCP only on trusted networks, and the
LAN-info characteristic lists only trusted interfaces. Kept as upstream wrote
it. The fork's Bluetooth write is not gated by it: on an untrusted network
desktop copies still reach the phone over Bluetooth, while the Wi-Fi fetch of
a long text and Sync Clipboard's Wi-Fi pull are refused. Left as is and noted
in `BLUETOOTH-CLIPBOARD.md` (removed in the 2026-12-12 rebase) (Security); whether the
write should honour the gate is a decision for later.

### Bluetooth discovery, `LanInfoService` (#313) — absorb

tetherd registers its own GATT service at handle `0xf000` with the daemon's
addresses; the app reads it with `retrieveConnectedPeripherals` when mDNS
finds nothing. Sits beside the fork's `ClipboardGattClient` in `main.cpp`
(conflict, both kept). Two findings for the fork:

- Upstream's app connects to tetherd's GATT server as a central over the
  shared LE link. BLUETOOTH-CLIPBOARD.md said that never completes; corrected
  to say it failed for the fork in September and works upstream, cause not
  isolated.
- `Info.plist` merged with two `NSBluetoothAlwaysUsageDescription` keys
  (upstream's for discovery, the fork's for the clipboard). Git reported no
  conflict. Fixed in `0cdcc44`: one key, text covering both, also in the
  target's `INFOPLIST_KEY_` settings.

### `upstream/feat/ble-ios-sync` (#336, not merged) — informs, nothing to absorb

The maintainer's plan for background clipboard: a notify characteristic on
the LAN-info service carrying only `{"v":1,"seq":N}`, and the woken app pulls
over mTLS. He rejects clipboard data over Bluetooth because it bypasses mTLS
pinning and trusted networks. His spike (2026-11-27) found what the fork
found in September: the woken app can fetch the clipboard but cannot write
`UIPasteboard` in the background. #336 was closed; the discussion continues in
zackb/tether#316, with "tap to copy" notifications as the suggested next step.
That is what the fork's Bluetooth push already does, with the data on the
link. The plan also lists a "Send clipboard to computer" App Intent as later
work, which the fork's intents cover.

### `8381b0a` appearance setting (#304) — absorb

`AppearancePreference.sharedDefaults` uses `UserDefaults(suiteName:)` on the
App Group without the container check the fork added to
`CertificateManager.sharedDefaults`. Without the group (sideload build) the
suite should fall back to the app's own container, so the setting would
still work; not checked on the phone. The Share Extension it is meant to
reach is not in the sideload build anyway.

### Other conflicts resolved

- `net.cpp` `bt_send_message`: upstream moved the body into
  `send_bt_message_async`; kept that, the fork's (later removed)
  `bt_clipboard_advertise` branch went beside it.
- `net.cpp` TLS handler: upstream's `camera_start` and the fork's `speed_test`
  both kept.
- `TetherViewModel.swift`: upstream's `daemonCameraPort` kept next to the
  fork's on-disk `ClipboardHistoryStore`.
- `SettingsView.swift`: the fork's Bluetooth Clipboard section and upstream's
  Appearance section both kept, Bluetooth first.
- `README.md`: upstream's on-demand sharing paragraph kept above the fork's
  Bluetooth paragraph, at each fork commit that touched it.

## 2026-09-22: `9f9d1f2` → `779b8a4` (17 commits, 39 files)

Read in full: `248b958`, `620a631`, `eb60a58`, `afcb136`, `24c3d9d`,
`dee9bea`, `c7387cf`. Version bumps, merges and the flatpak doc change were
skimmed. Upstream's test suite (`ctest`, debug preset) was run on the rebased
tree: 7 failures (`DiscoveryTest.StateCallbackReportsOnlyChanges`, four
`HeadlessRuntime.*`, two `DialogRejection.*`), identical on a pristine
`upstream/main` worktree on the same machine, so they are environmental
(this shell has no Wayland session and no dialog binary), not from the
rebase.

### `248b958` feat: image clipboard transfer — absorb, with fix

What it does: the Wayland reader takes `image/png` when no text MIME is
offered (`pick_clipboard_mime`), caches PNG bytes beside the text, and the
daemon sends an image as a `file_start`/`file_chunk`/`file_end` transfer
tagged `"clipboard": "updated"|"content"` to sessions that announced
`clipboard_image` in a new `hello` message. The app answers `hello`, sends its
own images the same way tagged `"set"`, and writes received PNGs to the
pasteboard. 32 MB cap, PNG signature check, size check on completion, one
receiver per session, tests for the MIME pick and the receiver.

Read for: cache coherence between text and image, echo suppression, the
fallback for clients without the feature, memory and locking.

- Cache: an image selection sets the image cache and leaves the text cache
  alone; a text selection clears the image cache; `copy_to_clipboard` (text
  from a peer) clears the image cache, `copy_image_to_clipboard` primes the
  image cache first so the compositor's echo is not rebroadcast. Sound.
- `clipboard_send` refuses to push the stale text while an image is selected.
  **`clipboard_get` does not**: a session without the image feature (the
  fork's Shortcuts intents, `tether paste`, any older client) gets the text
  from before the image was copied, presented as current. The fork carries a
  fix (empty `content` while an image is selected) as its own commit for
  upstream.
- `broadcast_clipboard_image` holds `g_sessions_mutex` while writing up to
  32 MB of base64 to each session's TLS socket. The same pattern as
  `broadcast_message`, so no regression, but a slow phone now blocks every
  other broadcast for longer. Noted, not changed.
- The Wayland pipe read happens on the event loop in 64 KiB pieces. Fine for
  32 MB.
- Text wins over image when both are offered. Browsers copying an image
  usually offer `image/png` plus `text/html` and no `text/plain`, so the image
  is picked. Correct for the common case.

Fork impact: `WaylandContext` gained `set_clipboard_image_callback`; the
fork's Bluetooth write hangs off the text callback only, so an image copy
sends nothing over Bluetooth yet. Follow-up in
`BLUETOOTH-CLIPBOARD.md` (removed in the 2026-12-12 rebase) (limits section).

### `620a631` fix: stale or pending pairing requests are not cleaned — absorb

Pending Wi-Fi pairing requests get a timestamp and a one-hour TTL, pruned on
read. Old string-valued entries are migrated. Tested.

### `eb60a58` fix: improve mdns discovery — absorb

Despite the title this changes no publishing: it stores the last discovered
peer list so `tether status` and the GTK app can show it. Harmless. The
periodic `mDNS: Published` log line every 20 s is unchanged.

### `afcb136` fix(ios): app does not readvertise mdns after foregrounding — absorb

The app restarts its listener on `.active`, and an incoming connection is now
accepted while the app is in `connecting` or `pairing` (it cancels the
outbound attempt). Matches what the desktop side already did.

### `24c3d9d` + `dee9bea` fix(bluetooth): harden container pairing retries — absorb

Pairing resolves the device object live (`GetManagedObjects`) before each
attempt instead of trusting the debounced monitor snapshot, since a failed
`Connect()` can make BlueZ drop and recreate `Device1`. The agent's accepted
device path follows. `probe_secure_connections` falls back to a
`TETHER_BLUEZ_SECURE_CONNECTIONS` environment flag when `btmgmt` is
unavailable (containers). The review round removed a `PreferredBearer`
override that the first version had added. Tests cover the flag parsing and
the path refresh. No effect on cachy's existing bond.

### `c7387cf` feat: "Copy Code" OTP notification marks message as read — absorb

Desktop-side only.

### Fork changes made during this rebase

- `TetherMessage.swift`: the fork's `bt_clipboard_advertise` cases were added
  and later removed in the fork's own history; both edits conflicted with
  upstream's new `hello` case and were resolved to upstream's enum plus the
  fork's final state (no advertise cases).
- `BluezMonitor::invoke_async` (fork) sits beside upstream's
  `environment_flag` change in `monitor.cpp`. No overlap.

## Branch layout for upstreaming

See the layer table in [FORK.md](FORK.md#branches-and-layers): `kyle` is a
stack of layers on upstream, and a layer gets a branch only while its PR is
open.
