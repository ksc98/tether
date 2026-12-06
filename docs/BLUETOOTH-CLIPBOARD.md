# Bluetooth clipboard push

Desktop clipboard changes reach the iPhone while the Tether app is in the
background, over the Bluetooth LE link the phone already keeps for
notification mirroring. This document is the specification: what the feature
promises, the constraints that shaped it, the protocol on the link, and the
behaviour of each side.

## Goal

Copy text on the Linux desktop and have it available on the iPhone with the
app closed, within a second, with one tap on the phone.

## iOS constraints that shape the design

- An app can read or write `UIPasteboard` only while it is the frontmost app.
  Calls from a backgrounded app return nil and write nothing. This is why
  delivery ends in a notification with a Copy action rather than a silent
  clipboard update: the tap brings the app to the front, and only then can it
  write the pasteboard.
- The Wi-Fi mTLS connection exists only while the app is in the foreground.
  The app closes it on `scenePhase == .background`, and iOS suspends the
  process shortly after. The Wi-Fi socket cannot wake the app.
- The iPhone holds an LE link to the desktop for ANCS (notification
  mirroring). The phone is the central on that link. The phone's own GATT
  server is reachable on that link, and iOS wakes an app that serves a
  characteristic when a client writes to it (`bluetooth-peripheral`
  background mode). That is the path this feature uses.
- The other direction, the app as a central reading tetherd's own GATT
  service, failed here in September 2026: a `connect()` from the app (scan,
  `retrievePeripherals` or `retrieveConnectedPeripherals`) never completed and
  no ATT traffic appeared. Upstream has since made it work: its Bluetooth
  discovery reads tetherd's LAN-info service through
  `retrieveConnectedPeripherals` while LE is up (`docs/BLUETOOTH.md`,
  2026-11-05, zackb/tether#287), and the background-clipboard spike on
  upstream's `feat/ble-ios-sync` subscribed to a notify characteristic there
  and was woken by it (zackb/tether#336). Why the fork's attempt failed was not
  isolated. Upstream pins its service at handle `0xf000` because iOS reads
  cached handles after a re-registration, which may be the difference. The
  same spike confirmed the pasteboard rule above: a woken app pulled the
  clipboard over mTLS but could not write `UIPasteboard`.
- iOS relaunches a terminated app for a `CBPeripheralManager` event when the
  manager was created with a restore identifier, unless the user force-quit
  the app and never opened it again.

## Roles

The roles mirror ANCS.

| Side | LE role | GATT role | Job |
|---|---|---|---|
| iPhone (Tether app) | central | server | serves the clipboard characteristic, shows the notification |
| Linux (tetherd) | peripheral | client | writes each clipboard change into the characteristic |

Nothing needs to be discovered or advertised. The phone is already connected,
and BlueZ enumerates the phone's GATT table on that link. When the app adds
the service, iOS indicates Service Changed to the bonded desktop and BlueZ
re-enumerates.

## Protocol

### Identifiers

| | UUID |
|---|---|
| Service (primary) | `467df1f1-c20a-448e-ba52-4c46bf02c66b` |
| Characteristic | `a643d06f-b1d0-40c0-8d71-a752b08e0abc` |

The characteristic has the `write` property and the
`writeEncryptionRequired` permission. The bond between phone and desktop
encrypts the link, so an unbonded peer in range cannot set the clipboard.

### Value

One write per desktop clipboard change. The value is UTF-8 JSON of at most
512 bytes (the ATT attribute limit):

```json
{"seq": 17, "len": 1832, "text": "The first part of the clipboard…"}
```

- `seq`: strictly increasing across daemon restarts: the larger of the
  previous `seq` + 1 and the wall clock in milliseconds. The phone ignores a
  value whose `seq` is not greater than the last one it applied (it remembers
  that across its own relaunches), so a redelivered or reordered write cannot
  regress the clipboard, and a restarted daemon is not mistaken for a replay.
- `len`: byte length of the full clipboard text on the desktop.
- `text`: the clipboard text, cut at a UTF-8 character boundary so that the
  whole document fits in 512 bytes. JSON escaping counts toward the limit.

The phone treats the text as complete when `text.utf8.count >= len`. When it
is shorter, the phone fetches the full text over Wi-Fi (see below).

### Write semantics

tetherd calls `WriteValue` with `type = request`. BlueZ sends an ATT Write
Request when the value fits the MTU and a prepare/execute long write when it
does not. The phone receives a long write as one `didReceiveWrite` batch of
offset chunks and reassembles them by offset before decoding.

### Fetching the rest over Wi-Fi

When `text` is an excerpt, the app opens a one-shot mTLS connection to the
last known daemon (the same path the Shortcuts intents use), sends
`clipboard_get`, and takes the `clipboard_content` reply as the full text when
its length reaches `len`. This runs inside a `beginBackgroundTask` window;
iOS grants a few seconds after a Bluetooth wake, enough for one round trip.
If the fetch fails, the notification carries the excerpt and its title says so.

## Daemon behaviour (`src/core/src/bluetooth/clipboard_gatt.cpp`)

`ClipboardGattClient` owns one writer thread and a single pending slot.

1. `update(text)` runs on the network loop for every desktop clipboard change
   (the same callback that broadcasts `clipboard_updated` over Wi-Fi, so it is
   skipped when **Share the clipboard automatically** is off), for a
   `clipboard_set` from a local client (the CLI) while automatic sharing is
   on, and for `tether share` (`clipboard_send`) of text, which pushes
   whatever the setting says. It bumps `seq`, encodes the value, stores it as
   the pending value, and wakes the writer. A newer value replaces an older
   pending one. `update(text, false)` bumps `seq` and writes nothing: used for
   `clipboard_set` from the phone itself, and from a local client while
   automatic sharing is off.
   The writer sends only after the clipboard has been quiet for 2 seconds, so
   a burst of copies becomes one write and one notification. The Wi-Fi
   broadcast is not delayed.
2. The writer finds the phone: the device whose address matches the
   supervised address in the Bluetooth config, else any device with an Apple
   modalias whose LE bearer is connected.
3. It looks the characteristic up once per phone through
   `GetManagedObjects`, matching `org.bluez.GattCharacteristic1` objects under
   the phone's device path by UUID, and caches the path.
4. It writes. On `UnknownObject` or `UnknownMethod` (the phone republished
   its services and the path moved) it looks the path up again and retries
   once.

Log lines, in `$XDG_STATE_HOME/tether/tetherd.log`:

| Line | Meaning |
|---|---|
| `clipboard sent to the phone (N bytes)` | the write was acknowledged |
| `clipboard not sent, no phone on Bluetooth` | no supervised or LE-connected Apple device |
| `clipboard not sent, the phone does not serve the clipboard characteristic (…)` | the app is not running, the toggle is off, or BlueZ has not re-enumerated yet |
| `clipboard write failed: …` | BlueZ refused the write; the text is the D-Bus error |

The Wayland cache compare in `WaylandContext` stops the echo: text the phone
sent over Wi-Fi primes the cache before the compositor reports it, so the
change callback stays silent for it.

## App behaviour (`apple/Tether/Bluetooth/`)

### `DesktopClipboardMonitor`

- Creates a `CBPeripheralManager` on the main queue with restore identifier
  `net.jeedup.Tether.desktop-clipboard` and `ShowPowerAlert` off.
- On `.poweredOn`, adds the service with the one write characteristic. On
  `willRestoreState`, adopts the restored service instead of adding it again.
- On `didReceiveWrite`, reassembles the chunks, responds `.success`, decodes
  the JSON, applies the `seq` guard (last applied `seq` lives in
  `UserDefaults`), and either delivers the complete text or starts the Wi-Fi
  fetch.
- Keeps a 40-line trace (`trace`) of every step with timestamps. Settings
  shows it under the Bluetooth status as **Log**. This exists because iOS 27's
  syslog relay (`idevicesyslog`) does not show an app's `os_log` lines, so the
  screen is the only place a user can read them.
- The enabled flag is `TetherBluetoothClipboardEnabled` in `UserDefaults`.

### `DesktopClipboardService`

Process-wide singleton, created from `AppDelegate` at every launch so a
background relaunch has somewhere to deliver to before any view exists.

- App in front: hands the text to the view model, which writes the
  pasteboard when Automatic Clipboard Sync is on and records it in the
  clipboard history.
- Always stores the copy (text, `seq`, whether complete) in `UserDefaults`
  (`DesktopClipboardCache`), which the Sync Clipboard shortcut falls back
  to when the desktop is out of Wi-Fi reach.
- App in the background and *Notify on Desktop Copies* on (off by default):
  posts a local notification, category
  `TETHER_DESKTOP_CLIPBOARD`, title `Copied on <desktop name>` (with
  `(excerpt)` when the Wi-Fi fetch failed), body a one-line preview of up to
  200 characters, the full text in `userInfo`, time-sensitive interruption
  level. One fixed request identifier, so a newer copy replaces the previous
  notification instead of stacking.
- The category has one action, **Copy**, with the `.foreground` option. Both
  Copy and a plain tap open the app. The response handler writes the
  pasteboard itself, holding the text until `didBecomeActive` when the app is
  still coming to the front (iOS drops writes made during the transition). It
  does not go through the view model: after a background relaunch by
  CoreBluetooth no view exists, so the view model is never initialised, and
  a tap has to work in that state.

### View model

- `applyDesktopClipboard(text, explicit:)` is the single entry for desktop
  text from any transport. It dedupes against the last applied remote text so
  a change that arrives over both Wi-Fi and Bluetooth (app in front, both
  connected) is applied once. `explicit` (a notification tap) bypasses the
  dedupe and the Automatic Clipboard Sync setting.
- `bluetoothClipboardEnabled`, `bluetoothClipboardStatus` and
  `bluetoothClipboardTrace` back the Settings section.

### Settings section

**Bluetooth Clipboard** → toggle *Desktop Copies in Background*, a status row
(Off, Bluetooth is off, Not allowed in Settings, Starting, Ready) and the
**Log** disclosure.

### Info.plist

`UIBackgroundModes` = `bluetooth-peripheral`, plus
`NSBluetoothAlwaysUsageDescription`.

## Clipboard history

`ClipboardHistoryStore` (`apple/Tether/Clipboard/`) keeps the history on disk
under Application Support: `index.json` for the entries, `images/<uuid>.png`
for image entries. Every path records there: the Wi-Fi session (sent, got,
updated, image transfers), Bluetooth deliveries in the background, the Sync
Clipboard shortcut (both directions) and a tapped notification. A repeat of
an existing entry (same SHA-256) moves it to the top instead of duplicating.
Caps: 200 entries, 40 images, 32 MB per image. The Clipboard tab lists text
and thumbnails regardless of the connection state, with search, tap to copy,
swipe to delete, and a context menu (Copy, Send to Desktop, Share, Delete).

## Speed test

The Dashboard's Speed Test card measures the Wi-Fi session over about ten
seconds: five empty `speed_test` exchanges for the round trip (median), then
four seconds of continuous 512 KiB uploads (`speed_test` with `data`,
answered by `speed_test_ack` with the byte count) and four seconds of
continuous 1 MiB downloads (`speed_test` with `bytes`, answered by
`speed_test_payload`), three messages in flight at a time. Rates are for raw
bytes before base64, over the same TLS connection the clipboard uses, and
the card shows the live rate while a phase runs. The daemon caps a download
at 8 MiB and stores nothing.

## Related: Shortcuts actions

Independent of Bluetooth, the fork adds App Intents that run with the app in
the background, over a one-shot mTLS connection:

- **Send to Desktop Clipboard** (clipboard parameter, text or image): sets
  the desktop clipboard, `clipboard_set` for text, a `"set"` PNG transfer for
  an image. `Get Clipboard → Send to Desktop Clipboard` always pushes, even
  when the desktop is newer.
- **Get Desktop Clipboard** (returns text): `clipboard_get`. Pair with *Copy
  to Clipboard*.

Neither touches `UIPasteboard` itself, since iOS denies it to a backgrounded
app. The shortcut moves the clipboard across that boundary.

The clipboard parameter is an `IntentFile` (`[.image, .text]`), not a
`String`: given a `String` parameter, Shortcuts converts an image to its name
("Clipboard Oct 20, 2026 at 2.06 AM") before the app sees it. Text arrives as
a `.txt` file, or as RTF or HTML when it was copied as rich text, which is
sent as the plain text it reads as; images are converted to PNG, the only
type the daemon takes.
The parameter connects to the previous action's output on its own. Changing a
parameter's type unbinds it in shortcuts built before, which then open a file
picker; delete the action and add it again.

### Sync Clipboard

One action for both directions, meant for the Action Button or Control
Center: `Get Clipboard → Sync Clipboard → Copy to Clipboard`. iOS gives no
time for the phone's clipboard, the desktop reports one for its own
(`changed_at` on `clipboard_content` and on an image's `file_start`,
milliseconds on the desktop's clock; the Bluetooth write's `seq` is the same
clock), so the desktop is the side that can be known to be newer. The desktop
clipboard comes from a Wi-Fi `clipboard_get` after a `hello` announcing
`clipboard_image`, so an image selection comes back as the image. When the
desktop is out of reach, a complete Bluetooth copy (text only) stands in.

Content is compared by key: the text itself, or `image:<sha256>` for an image.

The clipboard parameter is optional. An empty phone clipboard gives Get
Clipboard no output, and a required parameter would stop the shortcut to ask
for a file; empty instead means there is nothing to push.

A double press is one sync. Presses run one at a time in the app, and each
remembers the phone clipboard it was given. A press given that same phone
clipboard again, with no new desktop copy, sends nothing and returns the
synced content: on a double press its Get Clipboard can run before the
previous press's Copy to Clipboard lands, so its phone clipboard is the one
that press replaced, and pushing it would undo it. The cost: copying on the
phone exactly what it held before the last press does not push; Send to
Desktop Clipboard does.

1. The desktop clipboard changed since the last sync (its `changed_at` is
   above the one remembered, and its key is not the last synced key) and
   differs from the phone's: **pull**. The desktop text or image is returned.
2. Otherwise the phone's key differs from the last synced key: **push**,
   as Send to Desktop Clipboard does. The phone's clipboard is returned.
3. Otherwise nothing changes.

The very first sync has no history, so the desktop would always look
changed; that press pushes the phone's clipboard instead.

The result is always what the phone should hold, as a file (`.txt` typed
`public.utf8-plain-text`, or `.png`), so the shortcut ends with *Copy to
Clipboard* unconditionally. The intent shows no dialog; the direction is
written to the app's Bluetooth log. The shortcut is built by hand on the
phone: iOS imports only `.shortcut` files signed by Apple's `shortcuts sign`,
which runs on macOS only and needs an iCloud login, so neither Linux nor a CI
runner can produce one, and no API lets an app install a shortcut. When both
sides changed since the last sync the desktop wins, because its change is the
one with a known time. State (last synced key, last desktop `changed_at`)
lives in the app's `UserDefaults`.

Control Center gives a control no long-press menu of its own, so "push even
though the desktop is newer" is a second control running the Send to Desktop
Clipboard shortcut.

## Security

- The characteristic requires an encrypted link. Only the bonded desktop can
  write it.
- The value carries the clipboard text in the clear inside the encrypted LE
  link, the same exposure the Wi-Fi path has inside mTLS.
- The desktop writes only to the phone it supervises (or, failing that, an
  LE-connected Apple device), never to an arbitrary peer.
- Nothing is advertised. The feature adds no discoverability to either side.
- The write ignores upstream's trusted-network setting (zackb/tether `ed889f3`):
  that gate covers mDNS and the TCP listener (a connection arriving on an
  untrusted network is refused), and the Bluetooth write depends only on the
  bond. On an untrusted network desktop copies still reach the phone over
  Bluetooth; the Wi-Fi fetch of a long text is refused, so the excerpt is
  shown, and Sync Clipboard falls back to the last complete Bluetooth copy.
  Whether the write should honour the gate is an open decision.

## Failure modes and diagnostics

| Symptom | Where to look |
|---|---|
| Status stays *Starting* | Log row: `add service failed` means BlueZ or iOS refused the service; Bluetooth permission denied shows as *Not allowed in Settings* |
| tetherd says the phone does not serve the characteristic | the app is not running (force-quit), the toggle is off, or BlueZ still holds the old GATT table. `bluetoothctl` → `gatt.list-attributes <phone>` shows what BlueZ sees |
| Notification arrives, tap does nothing | Log row should show `notification tapped`; if it does, the pasteboard write happened on the next active transition and the Clipboard tab lists the entry |
| No notification, no log line | the write did not reach the app: check tetherd's log, then `sudo btmon -t` filtered on `ATT:` for the Write Request |

Screenshots of the phone from Linux: mount the developer disk image with
`pymobiledevice3 mounter auto-mount`, run
`sudo ~/.local/bin/pymobiledevice3 remote tunneld` in the background, then
`pymobiledevice3 developer dvt screenshot out.png --tunnel ''`.

## Limits and future work

- Text only. The value has no binary field, so a desktop image copy reaches
  the phone over Wi-Fi alone: an image transfer (`file_start` with
  `"clipboard": "updated"`) while the app is in front, or the Sync Clipboard
  shortcut. The intended Bluetooth shape: the write says an image was copied,
  the notification reads *Copied an image*, the tap fetches the PNG over
  Wi-Fi and sets `UIPasteboard.general.image`.
- iPhone → desktop stays one gesture (Action Button / Back Tap → shortcut).
  iOS gives no background clipboard-changed event.
- The tap is the floor for background delivery, see the constraints above.
- Long text needs Wi-Fi for the remainder. A future variant could stream the
  rest over a second characteristic.
- Not upstreamable in this shape. Upstream's maintainer will not put
  clipboard data on Bluetooth (it bypasses mTLS pinning and trusted networks)
  and planned a doorbell instead: a notify characteristic on tetherd's
  LAN-info service, `{"v":1,"seq":N}` only, and the woken app pulls over
  mTLS (`docs/BG_CLIPBOARD_PLAN.md` on upstream's `feat/ble-ios-sync`). That
  plan stalled on the same pasteboard rule this feature works around with the
  notification and the Sync Clipboard shortcut.
