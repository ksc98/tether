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

1. If both sides already match, keep that value.
2. If the phone has a nonempty copy different from the last sync, **push**
   it, even if the desktop also changed. This includes the first press.
3. Otherwise **pull** a nonempty desktop copy if the phone is empty or
   the desktop changed (newer `changed_at` and different content).

Shortcuts supplies no phone copy timestamp. A change on both sides favors
the item on the phone where the shortcut was invoked. Use Get Desktop
Clipboard to force a text pull.

The clipboard parameter is optional: an empty phone clipboard gives Get
Clipboard no output, and a required parameter would stop the shortcut to ask
for a file.

Presses run one at a time. For two seconds after a successful press,
the same phone input is treated as a repeat. Its Get Clipboard may have run
before the previous Copy to Clipboard finished, so sending it back could
undo a pull. After that window, re-copying that item can push it again.

The result is always what the phone should hold, as a file (`.txt` typed
`public.utf8-plain-text`, or `.png`), so the shortcut ends with *Copy to
Clipboard* unconditionally. The action shows no dialog.

The shortcut is built by hand on the phone: iOS imports only `.shortcut`
files signed by Apple's `shortcuts sign`, which runs on macOS only with an
iCloud login, and no API lets an app install a shortcut. Control Center gives
a control no long-press menu, so "push even though the desktop is newer" is a
second control running a Send to Desktop Clipboard shortcut.
