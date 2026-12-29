# Fork notes: building, installing, debugging

This fork (`ksc98/tether`, branch `kyle`) carries the Shortcuts clipboard
actions ([SHORTCUTS.md](SHORTCUTS.md)) and a few smaller features, as layers
on upstream (below). Upstream is `zackb/tether`. This file is the working
manual for the fork.

For direct background clipboard sync, see [Automatic iPhone clipboard](DEVELOPER-CLIPBOARD.md).

## Branches and layers

The fork has two branches: `main` (upstream's, untouched) and `kyle`.
`kyle` is upstream plus a stack of layers, oldest first. Each upstreamable
layer is one feature with its tests and docs, on top of the layers below it;
the fork-only layer sits on top. CI builds from `kyle`.

| # | Layer | Holds | Top commit (subject) |
|---|---|---|---|
| 1 | `clipboard-changed-at` | daemon: `changed_at` on `clipboard_content` and on the image reply, one shared `clipboard_get` reply; PROTOCOL.md | `daemon: clipboard_get reports when the clipboard last changed` |
| 2 | `shortcuts-clipboard-intents` | Send to / Get Desktop Clipboard and Sync Clipboard actions, text and images; `ShareSender.fetchClipboard`; SHORTCUTS.md | `ios: Shortcuts actions that sync the clipboard without opening the app` |
| 3 | `clipboard-history` | the app's clipboard history kept across launches, shared with the Shortcuts actions; repeats move to the top, 200 entries; search, swipe to delete, Clear, Share/Send menu, shown while disconnected | `ios: clipboard history kept across launches, with search and per-entry actions` |
| 4 | `speed-test` | daemon `speed_test`, the Dashboard card; PROTOCOL.md | `speed test over the Wi-Fi session` |
| 5 | `bluetooth-sync-switches` | `messages_enabled` / `contacts_enabled` in `bluetooth.json`: switch MAP or PBAP off for good (`--bt-release` lasts only until a restart) | `bluetooth: messages_enabled and contacts_enabled turn MAP and PBAP off for good` |
| – | on top of the fork-only layer, not yet folded in | `le-only` (Bluetooth LE without BR/EDR, for the doorbell with mirroring and audio off), the iOS receive-buffer fix, speed-test fixes, `clipboard_notify_phone` (a copy no longer has to notify the phone) | `bluetooth: LE alone when nothing uses BR/EDR, and with mirroring off` |
| 6 | fork-only | sideload CI workflow and entitlements, App Group fallback, justfile, `apple/DevBuild`, ANCS match for the sideload's bundle id, these docs | top of `kyle` |

Layer 2 needs layer 1 (Sync Clipboard reads `changed_at`), and layer 3
records the layer-2 actions into the history. Layer 4 needs nothing below it
in code, but sits on the same files, so it applies cleanly only on top of the
layers under it.
Layer 5 touches only the daemon's Bluetooth config and applies on upstream alone.

Find a layer's top commit by its subject:

```
git log -1 --format=%h --fixed-strings --grep='speed test over the Wi-Fi session' kyle
```

To PR a layer, give it a branch, push it, open the PR against upstream's
`main`, and delete the branch once the PR is merged or closed:

```
git branch shortcuts-clipboard-intents <top-sha>
git push origin shortcuts-clipboard-intents
gh pr create -R zackb/tether --base main --head ksc98:shortcuts-clipboard-intents
git push origin --delete shortcuts-clipboard-intents   # after the merge
git branch -D shortcuts-clipboard-intents
```

A PR against upstream's `main` carries every unmerged layer below it: GitHub
cannot base a PR in `zackb/tether` on a branch of the fork. For a stacked
series, open the lowest layer's PR first and say in each later PR which one it
builds on; once the lower one merges, rebase the later branch on
`upstream/main` and its diff shrinks to its own layer.

After an upstream merge or release, rebase `kyle` and push it:

```
git fetch upstream
git switch kyle
git rebase upstream/main
git push --force-with-lease origin kyle
```

A layer upstream merged leaves empty commits: drop them, and its row here.
Each rebase onto upstream gets an entry in [UPSTREAM-REVIEW.md](UPSTREAM-REVIEW.md):
what upstream added, whether it was read, the verdict, and any fork feature
dropped because upstream now covers it.

## Desktop side

```
just install
```

Builds the Arch package `tether-ksc98-git` from the current checkout with
`makepkg`, installs it with `pacman -U`, and restarts `tetherd`. The PKGBUILD
in the repo points at upstream's git; the recipe rewrites its `source=` to
`git+file://<checkout>#branch=<current>`, so commit before installing.
The package provides and conflicts with `tether` and `tether-git`, so `--ask 4`
answers the replace prompt when an upstream build (`tether-git`, `tether-bin`)
is installed. paru never touches it: no AUR package has that name, so the fork's
daemon is never swapped for upstream's and nothing needs `IgnorePkg`.

Plain builds for a compile check: `cmake --preset release && cmake --build
--preset release` (binaries under `build/release/`).

`just install` restarts `tetherd.service` (user unit) when it is enabled, as
it is on cachy; otherwise it kills the client-spawned `tetherd` and any
`tether` command starts the new binary. Check `tether --version` against
`pacman -Q tether-ksc98-git` after an install. The log is
`$XDG_STATE_HOME/tether/tetherd.log`.

## iOS side

### Why the app needs a Mac

Shortcuts finds an app's actions through `Metadata.appintents`, generated by
Xcode's `appintentsmetadataprocessor`. Nothing on Linux produces it, so
`.github/workflows/ios-sideload.yml` builds the app on a `macos-26` runner on
every push to `kyle` that touches `apple/`, ad-hoc signs it with
`apple/Tether-sideload.entitlements`, drops the Share Extension (see below)
and uploads `Tether.ipa`. A second job compiles the same target for macOS:
upstream's Mac client builds from the same sources since v0.3.9, so the
fork's iOS-only code (the Shortcuts actions) sits behind `#if os(iOS)`. `workflow_dispatch` runs it on any branch
(`gh workflow run ios-sideload.yml --ref <branch>`).

```
just ios-build          # build on home@m4m-1 (Xcode 27) over ssh, install over USB
just ios-install        # fallback: newest successful CI IPA → xtool install --usb
```

**Xcode is not installed on m4m-1 right now** (removed in the 2026-11-19 host cleanup). Reinstall it with the `xcodes` command below before using `ios-build`; until then `ios-install` (the CI IPA) is the path.

`ios-build` is the normal path: it rsyncs `apple/` to the mini, runs the
same `xcodebuild` as the workflow, and installs the result. It builds the
working tree as it is, so uncommitted changes can be tried on the phone
without a push, in about a minute. The mini got Xcode through `~/bin/xcodes
install --latest --experimental-unxip --directory /Applications --select`
(Apple ID login, once), then `sudo xcodebuild -license accept` and
`-runFirstLaunch`. The CI workflow stays as the fallback when the mini is
down.

`xtool install` re-signs with the personal team: the bundle becomes
`XTL-<id>.net.jeedup.Tether`, a separate app from the App Store Tether with
its own pairing. Claude Code's sandbox blocks the usbmuxd socket, so the
install runs unsandboxed.

The sideload build has no App Group and no Share Extension. xtool provisions
App Groups only with Apple-ID login (the ASC API key path skips it silently),
and a re-signed extension would land in a different keychain group from the
app anyway. The App Intents run in the main app process and are unaffected,
so the fork sends images through them (Send to Desktop Clipboard, Sync
Clipboard) instead of upstream's share-sheet "Copy to Clipboard".

### Type-checking on Linux before pushing

Compile the app sources against the iOS SDK without Xcode, so a broken push
never reaches CI:

1. A scratch `darwin.artifactbundle` beside the real one
   (`~/.config/swiftpm/swift-sdks/darwin.artifactbundle`): symlink
   `Developer/` and `toolset/`, copy `info.json` and `swift-sdk.json`, and a
   `toolset.json` with the shared xros `-target` removed and no empty
   `cCompiler` entry (SwiftPM rejects one). The shared file stays as it is.
2. A scratch SwiftPM package with an executable target over a *copy* of
   `apple/Tether` (a script strips `#Preview` blocks, the previews macro
   plugin does not exist on Linux), depending on
   `apple/TetherFramework` by path, with `swiftLanguageMode(.v5)`,
   `.defaultIsolation(MainActor.self)` and the approachable-concurrency
   upcoming features to match the Xcode target.
3. `swift build --swift-sdk arm64-apple-ios --swift-sdks-path <scratch>`.

Capture the build output in a variable and test for `Build complete` before
committing. A pipeline into `head` hides the compiler's exit status.

The harness strips `#Preview` blocks, so they are the one thing it does not
check. Keep them trivial (`TetherViewModel()`, no DEBUG-only helpers): the CI
build is Release, and a preview that references a `#if DEBUG` symbol fails
there.

### Local xtool build (unfinished)

`apple/DevBuild/` is a SwiftPM package that xtool can build into an `.app`
without the runner: a library product named in `xtool.yml`, the sources
copied in by `sync.py`, and `Metadata.appintents` taken from a CI IPA and
listed under `resources:` so Shortcuts still lists the actions. It is blocked
on the same xros toolset pin. xtool reads SwiftPM's config from
`$XDG_CONFIG_HOME/swiftpm`, so a fake `XDG_CONFIG_HOME` whose
`swiftpm/swift-sdks` holds the clean bundle and whose `xtool` links to the
real `~/.config/xtool` is the next thing to try. `HOME` has to stay real:
xtool's launcher script and swiftly live under it.

## Debugging on the phone

- `idevicesyslog -p Tether` shows framework lines from the app's process
  (which intent ran, what it received) but not the app's own `os_log` calls
  on iOS 27.
- Screenshots from Linux: `pymobiledevice3 mounter auto-mount` once per
  boot, `sudo ~/.local/bin/pymobiledevice3 remote tunneld` in the
  background (sudo needs the full path), then
  `pymobiledevice3 developer dvt screenshot out.png --tunnel ''`.
- Link traffic on the desktop: `sudo btmon -t`, filter on `ATT:`. The
  periodic `Read Request/Response len 11` pairs are tetherd's own link check.
- When tailing anything through a pipe from a background shell, use
  `stdbuf -oL` on every stage, otherwise the output sits in a buffer until
  the process exits.

## Bluetooth setup on this machine

These are host-level and survive package upgrades:

- `/etc/systemd/system/bluetooth.service.d/experimental.conf` runs
  `bluetoothd --experimental`, which ANCS needs. It has to be in place before
  pairing, or the bond has no LE half.
- The computer never takes the phone's audio: `~/.config/wireplumber/wireplumber.conf.d/51-no-phone-audio.conf`
  leaves the speaker and headset roles out of `bluez5.roles`, and `bluetoothd` runs with
  `--noplugin=hfp`. With messages, contacts and calls off too, nothing uses BR/EDR and the phone
  connects over LE alone: `BR/EDR: no`, `LE: yes` is the healthy state.
- `tether-btclass@hci0` sets the Class of Device to A/V Hands-Free after
  every `bluetooth.service` start, because iOS offers the Messages and
  Contacts toggles only to that class.
