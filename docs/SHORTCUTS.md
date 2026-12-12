# Shortcuts clipboard actions

The iOS app offers three App Intents that run with the app in the
background, each over a one-shot mTLS session to the paired daemon (the same
`ShareSender` path the Share Extension uses). None of them touches
`UIPasteboard`, which iOS denies to a backgrounded app; the shortcut moves
the clipboard across that boundary instead.

- **Send to Desktop Clipboard** (clipboard parameter, text or image): sets
  the desktop clipboard, `clipboard_set` for text, a `"set"` PNG transfer for
  an image. `Get Clipboard → Send to Desktop Clipboard` always pushes, even
  when the desktop is newer.
- **Get Desktop Clipboard** (returns text): `clipboard_get`. Pair with *Copy
  to Clipboard*.
- **Sync Clipboard**: both directions in one action, below.

The clipboard parameter is an `IntentFile` (`[.image, .text]`), not a
`String`: given a `String` parameter, Shortcuts converts an image to its name
before the app sees it. Text arrives as a `.txt` file, or as RTF or HTML when
it was copied as rich text, which is sent as the plain text it reads as;
images are converted to PNG, the only type the daemon takes. The parameter
connects to the previous action's output on its own.

## Sync Clipboard

Meant for the Action Button or Control Center:
`Get Clipboard → Sync Clipboard → Copy to Clipboard`. iOS gives no time for
the phone's clipboard, while the daemon reports one for its own (`changed_at`
on `clipboard_content` and on an image's `file_start`, see
[PROTOCOL.md](PROTOCOL.md)), so the desktop is the side that can be known to
be newer. The desktop clipboard comes from a `clipboard_get` after a `hello`
announcing `clipboard_image`, so an image selection comes back as the image.

Content is compared by key: the text itself, or `image:<sha256>` for an
image, after both sides go through the same PNG encode (otherwise a pulled
image read back by Get Clipboard has new bytes and is pushed straight back).

1. The desktop clipboard changed since the last sync (its `changed_at` is
   above the one remembered, and its key is not the last synced key) and
   differs from the phone's: **pull**. The desktop text or image is returned.
2. Otherwise the phone's key differs from the last synced key: **push**, as
   Send to Desktop Clipboard does. The phone's clipboard is returned.
3. Otherwise nothing changes.

When both sides changed since the last sync the desktop wins, because its
change is the one with a known time. The very first sync has no state, so
the desktop would always look changed; that press pushes the phone's
clipboard instead. State (last synced key, last desktop `changed_at`, last
press input) lives in the app's `UserDefaults`.

The clipboard parameter is optional: an empty phone clipboard gives Get
Clipboard no output, and a required parameter would stop the shortcut to ask
for a file.

A double press is one sync. Presses run one at a time, and each remembers the
phone clipboard it was given. A press given that same phone clipboard again,
with no new desktop copy, sends nothing and returns the synced content: on a
double press its Get Clipboard can run before the previous press's Copy to
Clipboard lands, so its phone clipboard is the one that press replaced, and
pushing it would undo it. The cost: copying on the phone exactly what it held
before the last press does not push; Send to Desktop Clipboard does.

The result is always what the phone should hold, as a file (`.txt` typed
`public.utf8-plain-text`, or `.png`), so the shortcut ends with *Copy to
Clipboard* unconditionally. The action shows no dialog.

The shortcut is built by hand on the phone: iOS imports only `.shortcut`
files signed by Apple's `shortcuts sign`, which runs on macOS only with an
iCloud login, and no API lets an app install a shortcut. Control Center gives
a control no long-press menu, so "push even though the desktop is newer" is a
second control running a Send to Desktop Clipboard shortcut.
