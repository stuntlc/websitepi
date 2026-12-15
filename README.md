<img width="1335" height="561" alt="image" src="https://github.com/user-attachments/assets/c8628458-28b7-4389-99c7-dc5f56eea0e2" />
a website for pi2 running bullseye 2023-05-03-raspios-bullseye-armhf-lite.img that can read sensors from the adafruit ads1115 and vma407  it can read volts via 2 alligator clips 
its also connected via adb to a android phone redmi 9a with lineageos20 and can use the cams , sensors ; modem , and flashlights via the website and has a pi2 serving the website and acting as router in to the CH6643 docsis modem for switching and providing internet and phone service via wifi calling on a samsung s24 or other devices that support wifi calling and has a sms backend to send sms via the website ... all in a compact package ... the 3d printed case is available on printables ==> https://www.printables.com/model/1793967-ch6643-modem
<img width="1335" height="552" alt="image" src="https://github.com/user-attachments/assets/a0649d76-f372-4d39-a468-0e326aae6dbe" />
<img width="924" height="1519" alt="790512706_10163740191961867_2442466053994383790_n" src="https://github.com/user-attachments/assets/d206737b-a8d2-40af-91be-8320d6ac5f52" />
<img width="2000" height="924" alt="790025319_10163740191771867_6652627003484103445_n" src="https://github.com/user-attachments/assets/c5726503-0c18-477a-823e-715bf1d5cd4f" />
<img width="1464" height="2048" alt="790256533_10163740191531867_2311640677831631583_n" src="https://github.com/user-attachments/assets/b4350a2a-b99b-43cd-8945-19526b68033d" />


#portability and so on 

The web interface adapts to desktop, tablet and phone screens. On smaller screens the control dashboard scrolls and uses larger touch targets; maps and dashboard panels resize or stack to fit.
The FM, LED and phone flashlight controls each have a compact OFF/ON switch.
The highlights refresh from the phone's active FM audio input, relay GPIO
pin level and phone flashlight brightness, including after reload. A
missing or uncertain reading leaves both sides unhighlighted. FM indicates an
active tuner input, not confirmed audible sound; the
relay reports the GPIO level, not physical lamp operation; an input-mode pin
can float and may not reflect the lamp. Readings refresh every 15 seconds and
after commands.

The Weather button opens its panel immediately while it fetches a plain-text
forecast from wttr.in, including its sun times and weather details. Terminal
color codes are removed for display. The Pi needs `curl`, internet access and HTTPS
certificate validation. Requests time out after 15 seconds and failures are
shown in the panel. The chart scrolls sideways on narrow screens, with the
forecast details shown separately below it. Deploy `index.html`, `cgi-bin/meteo.cgi`, and
`piscripts/meteo` together.

The Pi camera's live view and saved-photo preview are rotated in the browser;
new photos are saved without camera-side rotation. Existing photos remain
unchanged. The live view's rotation buttons still allow manual adjustment.

The whole package is run on a diy made battery pack with 8 cells and a small bms that acts as a ups .. and can be carried in a backpack and provide noc on the go and lights and so on for about 4 hours.  it can be put on a wall charger 17v 3a , it then charges until full and then runs off battery again so its not constantly pulling power from the wall , more tests need to be run on the exact hours and power draw 
it runs super cool and has no cooling fans inside the case the whole thing is passively cooled and runs pretty fast it boots up in around 1 min and can start providing internet in case off emergency 

## Backpack assembly

The current setup is mounted on a backpack, with the LineageOS phone and the
electronics on the outside. The second photo shows the backpack and components
before mounting.

![The assembled backpack with the phone and electronics mounted](backpack-assembled.png)
![The backpack and components before mounting](backpack-components.png)

## Phone video

On the main dashboard, **😄 RICK** opens the Rick Astley video in the phone's
browser. Paste a YouTube video link and select **Play on phone** to open another
video. Watch, shortened, Shorts, live and embed video links are supported; extra
parameters such as timestamps are not retained. The phone must be connected and
authorized over ADB, unlocked, online, and have a default browser configured.
**Stop video** stops the phone's browser, including other tabs playing media.
While a video is open, the dashboard shows a phone screenshot refreshed every
three seconds, rather than a live video stream. Stop video ends the refresh.
Anyone with access to the dashboard can request a screenshot of the phone screen.
The dashboard locks the phone in landscape and uses the browser's ADB debugging
interface to start full-screen playback and unmute the video. It restores the
previous rotation setting when stopped. Browser or YouTube restrictions may
prevent playback; the dashboard reports full-screen errors. The browser must
expose its WebView debugging interface over ADB, as Jelly does on the current
LineageOS phone.
The CGI uses the same default phone serial as the camera; set `PHONE_ADB_SERIAL`
in the web service environment to select another phone.

Install the browser-control dependency on the Pi as the web service user:

```
python3 -m pip install --user -r requirements.txt
```

For the isolated website account, create its private user-package directory
first if its home directory is root-owned:

```
sudo install -d -o websitepi -g websitepi -m 700 /var/lib/websitepi/.local
sudo -u websitepi -H python3 -m pip install --user -r requirements.txt
```

SMS and FM radio temporarily use portrait for their touch controls, then restore
the phone's previous rotation setting. The phone controls wait for one another
to avoid changing orientation during an SMS or FM operation.

## Phone sensors

The sensor dashboard uses a small Android helper to subscribe to the phone's
accelerometer and proximity sensors for each reading. The accelerometer is not
displayed on the dashboard because this phone reports unreliable values.
Install the helper from the Pi after connecting and authorizing the phone:

```
adb -s "$PHONE_SERIAL" push android/Sensors/websitepi-sensors.dex /data/local/tmp/websitepi-sensors.dex
```

Set `PHONE_SERIAL` to the phone serial shown by `adb devices`. The helper uses
Android internal APIs and was tested with this rooted LineageOS 20 phone;
other Android versions or ADB configurations may not support it. Reinstall
the helper if the phone is replaced or the file is removed. The page reports
partial data if the helper or a sensor cannot provide a reading. Proximity
is shown as FAR at the sensor's maximum range and NEAR below it. A helper
cannot correct faulty sensor hardware or calibration.
The light panel shows the time of the last Android light event using the
phone's clock; a reading can be old, and an unchanged time alone does not
prove a fault because Android reports this sensor on change.

The dashboard also shows the Pi's ADS1115 light input in volts and the
existing brightness categories; these are not calibrated lux measurements.
The pack-voltage graph uses the existing 470 kΩ / 39 kΩ divider on AIN0.
Verify the wiring and divider independently before attaching a battery: the
ADC input must remain within its supply-voltage limits.
The software calibration factor in `ads1115.py` is approximate and should be
checked against a suitable multimeter. Stored samples retain their original
values and calibration factors; the graph displays them using the current
factor when they are read from the log.

The page reads live pack voltage every ten seconds. The optional voltage timer
records one sample per minute even when the page is closed. It retains up to
10,080 samples in `battery-voltage.sqlite3` in the website log directory.
The graph starts fresh on each page load and shows up to 8,640 live readings
(about 24 hours at the normal refresh rate), with gaps at interruptions and
reboots. It defaults to a zoomed vertical scale to make small changes visible;
the full-scale button switches to a range covering at least 0 to 16.8 V,
expanding for readings outside that range. The displayed voltage range is the
minimum and maximum of the samples shown. Near-zero samples can mean the
sensing connection was disconnected; the graph cannot determine the cause.
The live reading displays `NO VOLTAGE // CHECK CONNECTION` below 0.1 V;
this is not proof that the battery or clips are electrically safe.
Its horizontal axis is sample sequence, not a
uniform time scale. Monitoring time is the time between the first and
latest sample in the current Pi boot, not confirmed time on battery. The
website cannot detect mains power, measure current or watts, determine state
of charge, or predict shutdown. It does not protect the battery or shut down
the system. Follow the battery and BMS manufacturer's safe operating limits;
do not deliberately run the pack until the BMS disconnects.

Install the updated runtime configuration before deploying any of the new
ADC readers. All ADS1115 readers must use the shared lock; old running loop
scripts must be stopped before switching. Copy `websitepi-runtime.conf` to the
Pi and install it first:

```
sudo install -m 644 piscripts/websitepi-runtime.conf /etc/tmpfiles.d/websitepi-runtime.conf
sudo systemd-tmpfiles --create /etc/tmpfiles.d/websitepi-runtime.conf
```

Then deploy `ads1115.py`, `volt.py`, `light.py`, `voltloop.py`, `lightloop.py`,
`battery_voltage.py`, `sensor.sh`, `read_light.py`, `pi-sensors.cgi`,
`sensors.cgi`, `sensors.html`, and `index.html` together. Copy the new shared
module before switching the existing readers. The new CGI must be executable.
Finally install and enable the timer:

```
chmod +x cgi-bin/pi-sensors.cgi
sudo install -m 644 piscripts/websitepi-voltage.service /etc/systemd/system/
sudo install -m 644 piscripts/websitepi-voltage.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now websitepi-voltage.timer
```

The service uses the dedicated `websitepi` account and its existing `i2c`
group access and log directory. Check `systemctl status websitepi-voltage.timer`
and `journalctl -u websitepi-voltage.service` if samples do not arrive. A
stale status indicates that the most recent sample is not from the current
boot or is over three minutes old. Back up the database separately if the
recorded history matters.

## Phone audio

Phone audio integration is currently working and many more plugins 

From a trusted LAN device, select **START MIC** on the UDP Mic page to rescan the USB phone link, stop any
old phone stream, clean up the old receiver, start the new receiver, and send
the phone app a start command over ADB. If the link cannot be detected, startup
stops with an error. Allow the
microphone permission on the phone first. If ADB is unavailable, start the app
manually using the host and port shown on the page. Press play on the audio
player if the browser blocks automatic playback. **STOP** stops the receiver
and sends the phone app a stop command. The receiver reports port conflicts
instead of killing unrelated processes. **TEST TONE** checks browser audio
without using the microphone. Browser audio and the phone-to-Pi UDP microphone
link are unencrypted.

The dashboard's **Signals** page uses the phone flashlight to transmit a typed
Morse message or a strobe at up to two flashes per second. Morse finishes
automatically; the strobe continues until **STOP**, and both end with the
light off. The service also attempts to turn the light off if it stops
unexpectedly; a disconnected phone can prevent this. Flashing light can trigger
photosensitive seizures. Stop a signal
before using the ordinary flashlight buttons or phone camera. Install and
enable `piscripts/websitepi-phone-light.service` for this feature.

The Bluetooth Mic uses the Pi 5's connected headset and PipeWire. The staged
script reports a missing Bluetooth microphone rather than restarting Bluetooth
or PipeWire; the isolated website account also needs separately restricted SSH
access to the Pi 5 before this feature can work.

## Modem LEDs

The **Modem LEDs** page provides experimental five-second tests for the
identified modem LED outputs. All outputs can be requested on or off; flash
modes are limited to those found in the modem's LED configuration. The three
outputs named blue are shown in blue; other colors are not verified and
arbitrary RGB colors are not supported. The ASCII display is a requested-mode
preview, not a reading from the modem.

The existing LED daemon remains running and can override a test. At the end,
the tool requests off for each tested LED; it cannot read or restore the
previous indication. Status indicators may be misleading, and a modem reboot
is possible. The command's exit status does not prove that the LEDs changed.
Do not use the tool when connection status must be trusted, and keep flashing
lights away from photosensitive people. If the modem disconnects or cleanup
fails, inspect it before trying again. A leftover
`/tmp/websitepi-modem-led.lock` blocks tests rather than allowing overlaps.

Deploy `modem-led.html`, `index.html`, and `cgi-bin/modem-led.cgi` together to
the Pi 2 website and make the CGI executable. The CGI uses the existing
trusted-device and same-origin gate and connects to the modem's existing
Telnet shell. The page and read-only access gate were checked on the target
website; a valid LED test from the page and its physical effect still need
verification.

## EYE launcher (Pi 5)

The **EYE** dashboard link opens a new tab with timestamped preparation output.
It uses the existing `/media/q/STORAGE/gods-eye-view` checkout on Pi 5.
Each launch refuses local Git changes, fetches the official origin, permits
only a fast-forward of `main`, runs `npm ci` when locked dependencies/runtime
change or packages are missing, runs `npm run doctor`, then starts
the app and verifies HTTP readiness before navigating to `http://10.0.0.50:1337`.
Ignored API-key/configuration files are preserved. Failed updates remain visible;
there is no automatic discard, reset, retry loop or success fallback. An install
or doctor failure after the update leaves the app stopped until corrected.

Pi 5 uses its existing Node runtime at
`/home/q/.nvm/versions/node/v24.21.0/bin`. Install `eye-control.py` under
`~/.local/lib/websitepi-eye/`, and install `websitepi-eye.service` and
`websitepi-eye-prepare.service` in `~/.config/systemd/user/`; reload the user
manager. User lingering must be enabled to keep the app running without an SSH
session. The server stays running after closing the tab but is not started on
boot until requested. Runtime logs: `journalctl --user -u websitepi-eye.service`;
preparation output/status: `~/.local/state/websitepi-eye/`.

Pi 2 uses `eye-bridge.py` and the `websitepi-eye.socket` /
`websitepi-eye@.service` system units, following the other trusted CGI bridges.
Enable the socket and deploy executable `cgi-bin/eye.cgi`, `eye.html` and the
updated dashboard together. The bridge runs as `q` using existing Pi 5 SSH
access; the CGI requires a trusted device and same-origin POST to launch.
The app itself is directly accessible on the LAN, outside the dashboard gate.
Any LAN client may use configured provider quotas: do not expose it to the
internet. Rendering is mostly browser-side, but background feeds, file watching
and server caches can still consume resources without interaction.
Browser fullscreen requires a user gesture or F11; opening a new tab is not
permission to force browser fullscreen.

## Air quality map

The AIR page shows EU stations by default; GLOBAL shows stations from WAQI, and HEAT toggles the Google Air Quality overlay. To keep the map responsive, at most 500 stations within the current view are displayed, spread across the view. Touchscreen phones use a 100-station limit and a road map by default to reduce rendering load; the map type can still be changed. When more stations are available, zoom in to see more detail. The status shows the displayed and total valid stations in view.

For the isolated website service, install the existing Maps browser key as
`/etc/websitepi-sec/google-maps-key`, owned by root and readable by the
`websitepi` group. The browser receives this key, so restrict its allowed
HTTP referrers and APIs in Google Cloud, including the HTTP website hostname.
The legacy service continues to use `/home/q/.websitepi/google_maps_key`.

## Security and network status

The dashboard's **NET** button opens a page showing the observed IPv4 default
routes for the CH6643, Pi 2 and Pi 5, plus the Android ADB user's route lookup.
A route through the Pi 2 is labelled using its observed default interface;
neither this nor the phone lookup proves internet or tether connectivity.
The phone lookup does not send a packet and may not reflect every app's route.
While NET is open, the overview refreshes every minute. Pi 2 pings the modem,
Pi 5 and Windows PC on the LAN, and reports its own Ethernet carrier and phone
ADB connection separately. The modem pings Google DNS (`8.8.8.8`); Pi 2,
Pi 5 and the Android ADB user ping `google.com`. Results include command output
and timestamps and are shared across page requests: at most one ping per target
is started per minute. The Windows PC's internet access and route remain
unverified without a PC-side helper. A failed ping may be blocked and does not
prove a device or internet connection is down.

When NET is closed, the passive Pi 2 monitor watches local link and default
route events. It requests one rate-limited Pi 2 Google ping when it observes a
transition from a working default link to link or route loss; it does not
periodically ping. It cannot detect every upstream outage or infer an outage
from an idle connection. The expandable traceroute runs from Pi 2 to `google.com`
only when requested, using at most 15 hops and one probe per hop. It can show
unanswered hops or stop before reaching Google. These diagnostics do not switch
routes or provide automatic failover.

Deploy `index.html`, `net.html`, `cgi-bin/internet-status.cgi`,
`cgi-bin/internet-trace.cgi`, and
`piscripts/internet-route-status.py`, and `piscripts/internet-link-monitor.py`
together. Make the CGI scripts executable.
Install `piscripts/websitepi-internet-status.socket` and
`piscripts/websitepi-internet-status@.service` and
`piscripts/websitepi-internet-monitor.service` in `/etc/systemd/system`,
then run `sudo systemctl daemon-reload` and
`sudo systemctl enable --now websitepi-internet-status.socket websitepi-internet-monitor.service`. The services
uses the `q` account's existing SSH access to the Pi 5, ADB connection to the
phone and the modem's existing telnet shell. NET requires the existing
trusted-device access controls. The ping cache lives in the systemd service's
`/var/lib/websitepi-internet-status` state directory; apply the updated
service file and reload systemd when upgrading.

SEC opens on an unscanned map; **RESCAN** scans on demand and shows the updated
map. SEC uses the top buttons for the map, usage and trust; **TOOLS**
opens recon, DNS inspection, the Wi-Fi log and other tools. Open **INFO** for
explanations on touchscreens, or hover over it for a short hint. Use **PREV**
and **NEXT** to page through longer views. Select a map device to see its details and actions;
port positions remain manually confirmed. DNS inspection is limited to
observable traffic from associated Wi-Fi devices, not every network device.

The Wi-Fi connection log on SEC reads the local Realtek system log and groups
up to 100 recent events by MAC, with connection and disconnection counts and
expandable event details. These counts are not lifetime totals: the router log
can be cleared or overwritten, and its timestamps may be inaccurate. A MAC
address does not identify a person, and rejected attempts may not appear.
The Pi needs access to the Realtek management address at `192.168.100.254`.
Pi 2 uses `192.168.100.11/24` and Pi 5 uses `192.168.100.50/24` as secondary
addresses on their existing Ethernet connections; these are not VLANs. A PC on
the same Ethernet segment can use a separate unused `192.168.100.x/24`
secondary address without a gateway on that subnet. The current Windows PC
already has `192.168.100.10/24` on its `skunky` adapter. Confirm any new
address is not already in use. The Realtek management interface may expose
sensitive router information to devices that can reach it; use only a trusted
network.

Install `piscripts/realtek.service` and `piscripts/realtek.timer` in
`/etc/systemd/system`, disable the older directly enabled `realtek.service`,
reload systemd and enable `realtek.timer`. Three minutes after Pi 2 boots, the
timer runs the startup script once. To run it manually, use
`sudo systemctl start realtek.service`; inspect errors with
`journalctl -u realtek.service`. If the interface is already responding, the
command does nothing. Otherwise it checks for serial users, sends Ctrl+C
(which can interrupt a foreground Realtek command), waits for the shell
prompt, checks for an existing `webs` process and sends `webs&` once. There is
no automatic retry if startup cannot be confirmed; check manually before
retrying. Restarting the Realtek alone does not retrigger the boot timer.
Device policy drafts can record an optional LAN IP, a proposed MB limit, and a
proposed Wi-Fi decision for a MAC address. They are saved in
`security-policy-drafts.json` in the website's configured log directory.
They are **not enforced** and do not change the existing website trust list,
router ACL, or accounting rules. A blank limit means no proposed limit;
zero is a proposed zero-MB limit. IP addresses can change and MAC addresses
can be spoofed. Back up this file separately if the drafts must be preserved.
**TOOLS > RECON** offers **ARPWALK** for the modem's ARP and phone's IPv4
neighbor tables, and **WEBWALK** for a phone DNS/ping check and traceroute to
Google. Phone traceroute is limited to 10 hops; ping failure alone does not
prove DNS failed. Inventory, SMS log, alerts, reports and deep scan are also
under **TOOLS**. The legacy per-device SMS alerts are not rate limited.

An alternative Wi-Fi association SMS monitor is staged in
`piscripts/security_wifi_alerts.py` with matching service and timer files. It
is not installed or enabled by the existing setup and does not change legacy
alerts. It requires a separate `security-wifi-alerts.json` in the configured
log directory containing an `enabled` boolean and an international
`sms_number`; it refuses to run while legacy SMS alerts are enabled. Its first
observation establishes a baseline without messaging. It queues the first new
association, a warning after more than five in 15 minutes, and a summary of
subsequent associations at the end of that window. The timer checks once per
minute and sends at most one queued message per check. It counts attempts
before sending and caps them at 25 in any rolling 24-hour period. After a
reboot, old attempts conservatively block sends until the new boot has lasted
24 hours; a failed or interrupted attempt is not retried automatically.
Alert state is stored in `security-wifi-alerts-state.json`; loss or corruption
requires review rather than resetting it to bypass the limit. Initial setup
requires an explicit `security_wifi_alerts.py --initialize` after verifying
there have been no recent sends; it refuses to overwrite an existing state.
The bounded router log can miss events or lose continuity, and repeated identical events
may be indistinguishable. A continuity error stops alerts for review. The
existing phone UI sender can interrupt other phone use and does not verify
carrier delivery. This monitor has not been activated or tested by sending a
real SMS.

The SEC button opens a connection diagram with selectable devices; the manually
confirmed port order is Pi 2, empty, Windows PC, Pi 5. Port labels do not
reflect live port detection. Hover, focus or tap a device to see its OUI and
approximate traffic. The previous network diagnostics and reports remain
available in expandable sections.

The website listens on `http://10.0.0.11/` and accepts trusted devices on
`10.0.0.0/24`. On devices with a hosts-file entry mapping `skunkworkx.be` to
`10.0.0.11`, `http://skunkworkx.be/` also works without external DNS.
The inventory and protected MAC list are required. MAC addresses can change
or be spoofed; the trusted list is not a firewall. HTTP, including WebShell
commands, SMS, audio and video, is unencrypted and can be observed or altered
by someone on the network. Other services and hardware-switched connections
need their own access controls. Browser features requiring a secure context,
such as notifications, may not work over HTTP.

Install `piscripts/security-http.service` and `piscripts/security-http.socket`
under `/etc/systemd/system`, reload systemd, disable the old port-80 redirect
and enable the HTTP socket. The service runs as the dedicated `websitepi`
account, not `q`; copying the files alone does not provision the account,
inventory or hardware permissions. The account needs `dialout`, `i2c`,
`gpio` and `video` for corresponding hardware functions. Pi WebShell commands
run as that account, but modem and phone commands retain their existing remote
access. Bluetooth access needs separate provisioning. Access attempts are
logged locally and logging failures block requests. The access database is
owned by the website account, is not tamper-proof, and is pruned after 30 days.

The HTTP unit uses `/var/lib/websitepi/logs` for its mutable website data.
Create it with access limited to the website account and migrate the needed
inventory, labels and OUI data before switching services. Do not grant the
website account write access to the existing `q` log directory: `q` services
also write there. The legacy HTTP service keeps using the old directory.
Create `/var/lib/websitepi/media` with access limited to `websitepi` for
camera photos and their latest-photo marker. The service serves only JPEG photos
and that marker from this directory after the same access checks; the legacy
HTTP service continues to use `piscripts`.

The previous HTTPS source is available at GitHub tag
`restore-pre-http-20261201`; restoring it also requires its separate service
configuration and credentials. Do not start the older unauthenticated HTTP
service as a fallback.
Pi 2 FTP remains enabled for the modem's `/home/q/busybox.root`; its local
account logins are not encrypted. Pi 2 Telnet and Samba are disabled, while
the modem's separate storage services are unchanged.

## Power menu

The Power menu is linked below the Sensors voltage graph. It provides individual
Pi 5, Pi 2, phone and modem actions and coordinated shutdown/reboot. Close all
files and PC shares first; the modem cannot report every remote SMB client's
pending writes. Confirmation is required for every action. Unmounts are
normal unmounts, never forced; an error stops the sequence.

The Pi 5 helper checks Samba activity, stops Samba, unmounts detected USB and
SMB filesystems and requests the selected action. Individual unmount or a
failure after Samba stops leaves it stopped; restart it only after checking
and remounting storage. The modem's known
NTFS disk is synced and unmounted before its reboot. Global shutdown schedules
a modem-side reboot after a 180-second sleep, then schedules Pi 2 shutdown.
The SEC page displays the status and an estimated countdown to trusted devices;
the last status remains visible if the page disconnects. The countdown is
not proof that either Pi is off or that the modem reboot happened. The modem
can remount its SSD after reboot. If scheduling is uncertain or Pi 2 shutdown
scheduling fails, the modem reboot may still occur; do not assume it was
cancelled. Global reboot requests the modem reboot before scheduling Pi 2.
The phone must be the only authorized ADB device and
must have ADB root enabled. Pi 2's `q` account needs its existing verified
passwordless SSH access to Pi 5 and noninteractive sudo on both Pis.

Install `piscripts/pi5-power.py` as the root-owned executable
`/usr/local/sbin/websitepi-pi5-power` on Pi 5. On Pi 2 install
`piscripts/websitepi-power.socket` and `piscripts/websitepi-power@.service`
in `/etc/systemd/system`, reload systemd and enable the socket. The website
account may submit only fixed requests through the socket; the service runs as
`q`, which has existing administrative privileges. The website's HTTP and
trusted-MAC checks are not protection against an attacker on the local network.
Only enable this control on a trusted network.

The display can disconnect when the phone, modem or Pi 2 changes state. A
missing ping or ADB connection does not confirm power-off, and the website
cannot confirm Pi 2's own final shutdown. Check the device lights before
turning off the power bank; modem reboot does not prove its internal flash
writes are complete. No automatic low-voltage shutdown is configured.

The Pi 2 uses the distribution's `gpsd.service` and `gpsd.socket`, enabled at
boot, with `DEVICES="/dev/ttyACM0"` and `GPSD_OPTIONS="-n"` in
`/etc/default/gpsd`. Disable the old `gpsd-acm.service` if it is installed:
running it alongside the socket conflicts over port 2947. GPS data can arrive
without a satellite fix, especially indoors.

The Pi 5 STORAGE drive is mounted at `/media/q/STORAGE` through an `/etc/fstab`
entry using the filesystem UUID, `nofail`, `nosuid`, and `nodev`. `nofail`
allows boot to continue if the drive is missing; check the mount before using
the cross-build tools.

The shared phone UI and UDP Mic locks use `/run/websitepi`. Install
`piscripts/websitepi-runtime.conf` in `/etc/tmpfiles.d/` and run
`systemd-tmpfiles --create` before deploying all users of those locks together.
The directory is root-owned; the lock files are shared between `q` and
`websitepi`. Switching only one phone-control script would break coordination.

The optional `piscripts/websitepi-reboot.pkla` grants only the website account
the normal system reboot actions on polkit 0.105. Install it under
`/etc/polkit-1/localauthority/50-local.d/` as root before enabling the reboot
control. It does not grant sudo or access to root files. This permission allows
a compromised website account to reboot the Pi.

The optional `websitepi-sms-monitor.socket` and
`websitepi-sms-monitor@.service` allow the website account to start only
`smschecker.service`. Install both units as root, then enable the socket.
The website reports an error if the monitor cannot be started.

SEC reads the optional IEEE MA-L CSV registry from the website log directory
before the system OUI files; keep it current to recognize newer prefixes. A vendor lookup
identifies the registered prefix, not the device model, and randomized MAC
addresses cannot reliably identify a vendor. The registry is not downloaded
automatically. For the legacy service, update it on the Pi with:

```
curl -fL -o logs/ieee-oui.csv.new https://standards-oui.ieee.org/oui/oui.csv &&
  mv logs/ieee-oui.csv.new logs/ieee-oui.csv
```

The SIM bar shows the last known balance against a 15 GB allowance. After the
reported recharge, it stays unknown until a carrier reading is obtained;
**TOOLS > SIM INFO** shows the source, recharge reminder, manual check and any check error. Install
`websitepi-sim-check.service` and `websitepi-sim-check.timer` to automatically
check at most every 30 minutes. A due check waits and retries while the phone is not awake,
unlocked and on its home screen, while FM is active, or while website phone
video mode is active. The phone must be available over ADB. A check opens the
dialer and dismisses its USSD dialog; avoid using the phone until it finishes.
If the carrier response cannot be parsed, the previous balance remains visible
with an error rather than being treated as zero. The bar is not a carrier bill.
Phone `ccmni0` and `rndis0` RX/TX counters
show MiB since each interface was last reset. They overlap and are not carrier
billing totals. The optional `security-usage.service` counts IPv4 client traffic
forwarded through Pi `eth0` and phone `usb0`. Its per-device figures are
approximate: they start after discovery and may miss or misattribute traffic
during discovery, address changes, or downtime. They exclude Pi and phone
traffic and are not carrier billing totals. Quotas and client blocking are not
implemented; switched LAN traffic may bypass the Pi and modem CPU.
SEC also reads the Realtek switch's per-station Wi-Fi counters when its serial
console is free. These include local traffic, reset on reconnect, and cannot be
used as per-device SIM billing totals. A busy or unavailable serial console is
reported on the page rather than interrupted.

On the tested Realtek radio, a temporary driver ACL disconnected a Wi-Fi client
without a switch reboot. This was a manual test, not SEC enforcement: the
client needed to reconnect and the rule was not persistent. A separate manual
test temporarily disabled the Pi 5's Ethernet port and restored it; this
isolates the whole port, not individual devices behind a shared connection.
Neither mechanism is integrated into SEC.

To install the accounting service on the Pi:

```
sudo install -d -o root -g root -m 755 /var/lib/websitepi-sec
sudo install -o root -g root -m 755 piscripts/security_usage.py /usr/local/sbin/websitepi-security-usage.py
sudo install -o root -g root -m 644 piscripts/security-usage.service /etc/systemd/system/security-usage.service
sudo systemctl daemon-reload
sudo systemctl enable --now security-usage.service
```

The service adds only non-blocking iptables accounting rules. The rules remain
after stopping the service so their counters can be recovered when it restarts;
they are cleared by a reboot. The page reports stale data when the service stops.

#storage

There is also a 500gb ssd atached to the usb port on the modem that stores files and shares them to all connected devices over smb and ftp 

#nfs storage is now also implemenented from a windows server 2025 to the modem i shared a 1tb ssd mounted in the modem 
puma5 kernel modules where needed for this and ai and ti helped me compile them , and there or other modules now also for keybord and mouse input and dongles like usb audio or usb networking or gadgets and so on 
some fotos and a benchmark of the nfsv3 share on intel puma 5
<img width="2048" height="1080" alt="939744800_10164303072631867_5661254261510253216_n" src="https://github.com/user-attachments/assets/da8b12b2-491f-4623-92e4-6100d609a112" />
<img width="2048" height="1080" alt="939670752_10164303176791867_7384414469653084397_n" src="https://github.com/user-attachments/assets/d1dc49e0-3faa-49be-82d6-db9d5bf4694a" />
