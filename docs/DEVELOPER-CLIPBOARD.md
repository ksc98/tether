# Automatic iPhone clipboard

The optional Linux user service `tether-devlink` connects a single trusted
iPhone directly to tetherd. Copy on either side to send text or an image
without opening the iPhone app or running Sync. The normal app, Shortcuts
and Bluetooth settings remain available.

## Setup

Use only on a personal desktop and phone. This gives the computer developer
access and shares new clipboard data, including potentially sensitive items.
The desktop ignores selections marked with the password-manager hint.
The phone cannot reliably identify secrets. Pause sharing before copying
anything private. The helper saves the selected device ID, never clipboard
data. Clipboard managers and the regular Tether app can keep their own history.

1. Install the fork with `just install`. Install libimobiledevice, usbmuxd
   and a Python 3.11+ environment with pymobiledevice3 and Pillow. Tested with
   `uv tool install --with pillow pymobiledevice3==11.40.1`.
2. Enable Developer Mode on the phone, unlock it, connect over USB and trust
   this computer. For Wi-Fi, set up RemotePairing with
   `pymobiledevice3 lockdown remotepairing --pair` if needed. Trust only
   the intended LAN in Tether. Leave automatic clipboard sharing enabled.
3. Run `tether-clipboard enable` with just that phone attached. This stores
   its identifier under the user config directory in `tether/devlink-device`
   and starts the service at login. Check `tether status` for the
   **Developer clipboard** transport. This connection is separate from
   the number of connected Tether apps.
4. Stop and disable with `tether-clipboard disable`. Subsequent runs of
   `tether-clipboard enable` reuse the saved device without USB. To switch
   phones explicitly, connect the new phone and run `tether-clipboard select`. Run
   `journalctl --user -u tether-devlink.service` for connection diagnostics.

The service tries the selected phone via paired Wi-Fi, then USB. It never
pairs an arbitrary device. It runs without root or a system TUN interface.
On iOS versions needing a developer image, pymobiledevice3 can mount it
after unlock. A fresh mount can require internet access. After reboot,
unlock once. If the automatic mount fails, check
`pymobiledevice3 mounter auto-mount` with the phone connected.

## Synchronization

The helper subscribes to phone clipboard notifications and checks the
change counter every 15 seconds as a fallback. It requests the primary
representation only, since asking for every rich type can stall iOS.
Text, plain URLs, PNGs and supported images converted to PNG can cross.
The PNG limit is 32 MiB. Some rich copies with secondary representations
only, files, empty selections and unsupported types are skipped.

The daemon sends desktop selections over its private Unix socket. The
helper serializes device reads and writes, using the nonce and change
counter from each write reply to ignore its own notification. A desktop
revision prevents a slow phone read from replacing a newer desktop copy.
A reconnect starts from the current values without overwriting either
side. Changes made while disconnected and truly simultaneous copies have
no reliable global order. Use the explicit Send or Get action to resolve
those cases. Disabling automatic sharing pauses the bridge in both directions.

## Tests

Run `PYTHONPATH=scripts/devlink python test/test_devlink.py` with the
pymobiledevice3 interpreter. The desktop CTest suite covers registration
and disabled sharing. For a live check, copy distinct text and PNGs each
way, verify the selections, restart the service, then repeat unplugged.
