# Camera Viewer

Camera Viewer is a native Linux desktop viewer for security cameras.
O-KAM Pro and Imou Life account cameras, local RTSP cameras, Imou cameras with local RTSP access, configured iCam365 native connections, and V380 cameras over their local protocol are supported.
It uses Qt for the interface, mpv for H.264 and H.265 playback, and the MIT-licensed [O-KAM Native Bridge](https://github.com/oleandor/okam-ha-native) for O-KAM camera discovery, wake-up, and encrypted P2P transport.
It does not require Home Assistant, Wine, Waydroid, or the phone while viewing.

## Install

Requirements: Python 3.11 or newer, PyQt6, python3-xlib, mpv, ffmpeg with ffplay, Git, and the `ping` command for standby.
O-KAM and Imou accounts also require `secret-tool` with an unlocked desktop keyring and network access to their account services.
On this computer these programs are already installed.

```sh
git clone --recurse-submodules https://github.com/EricBlanquer/camera-viewer.git
cd camera-viewer
./install.sh
```

The installer creates a virtual environment, installs the pinned transport package and OpenCV 5.0 with NumPy 2, downloads and verifies the official wake configuration and [OpenCV Zoo YOLOX-s model](https://huggingface.co/opencv/opencv_zoo/tree/main/models/object_detection_yolox), and adds a **Camera Viewer** application launcher.
It also starts Camera Viewer in the notification area when the desktop session opens, without waking the camera until the window is shown.
It keeps the vendor wake configuration in `~/.local/share/okam-linux/vendor` with owner-only permissions.

## Use

Open **Camera Viewer** from the application menu or run `.venv/bin/python app.py` from this directory.
On first launch, the window opens automatically and offers a choice of O-KAM account, Imou Life account, RTSP camera, or local Imou camera.
The O-KAM sign-in form stays open while the account is checked and displays connection errors beside the fields so the password can be corrected immediately.
If a saved O-KAM login is rejected while the viewer is hidden, the window opens automatically and displays the error.
Camera setup and sign-in dialogs open on the video window's screen and stay within its usable area.
For O-KAM, the application saves the password in the desktop keyring and remembers the account in Qt settings.
Later launches start the last selected camera or Jardin automatically.
Use **Add camera > O-KAM account...** in the tray menu to add another account.
Use **Add camera > RTSP camera...** to add a camera by name, RTSP URL without embedded credentials, and UDP or TCP transport.
Use **Add camera > Imou Life camera (local)...** to add an Imou camera by local IP address, RTSP port, channel, camera username, and device password or safety code.
The device password is kept in the desktop keyring; saved camera settings and media-player command lines omit it.
Use **Add camera > Imou Life account...** to discover the cameras owned by or shared with your Imou Life account.
Sign into [Imou Open Platform](https://open.imoulife.com/consoleNew) with the same Imou Life account and complete its developer profile to obtain your own AppId and AppSecret.
Enter these application credentials, your account email, and the server region in Camera Viewer.
The AppSecret stays in the desktop keyring; account settings contain camera identities and names, and omit access tokens and temporary stream URLs.
Account discovery runs in the background and displays authentication errors in the open setup form.
The viewer authenticates with Imou's [HMAC-SHA256 request signature](https://open.imoulife.com/book/http/develop.html) and retrieves short-lived live and camera playback streams with separate camera-scoped tokens from the [official Imou player service](https://open.imoulife.com/book/js/sdk.html).
This connection uses the account credentials and does not require the camera's device password or the phone.
Live view, sound, photos, manual video and audio recording, zoom, and playback use the existing camera controls.
Supported pan, tilt, and saved positions use the shared movement panel.
The playback menu offers camera microSD recordings and local 24-hour recordings, with the same timeline, pause, seeking, speeds up to 8x, sound, photos, and clip saving.
Imou recording times retain the camera's local clock, with motion recordings shown in red and continuous recordings in blue.
Zero-duration camera files are omitted from the recording catalog while later pages remain accessible.
Cloud live and camera playback share a certificate-verified secure WebSocket transport exposed through loopback-only listeners.
Cloud live video uses RTSP, while cloud camera playback uses Imou's native recording transport and FFmpeg's DHAV demuxer for video, audio, pause, and supported camera playback speeds.
Accelerated camera playback is silent; normal speed restores sound.
Private upstream URLs and tokens remain in memory; player and recorder command lines contain only the loopback URL.
Camera clip saving runs in the background, publishes the complete file atomically, and removes temporary downloads on cancellation.
Cloud video consumes the account's Imou traffic allowance; continuous cloud recording requires an explicit opt-in in that account's form and the global continuous recording setting.
When the Imou traffic allowance is exhausted, the camera displays an explanation and pauses automatic reconnection; after adding traffic in Imou Cloud, use **Refresh camera list** to reconnect.
Use **Cameras > Imou Life account > Local video access > camera** to route live video, photos, local recording, detection, and microSD video playback and saving directly to that camera's RTSP service.
Enter its LAN address, camera username, and device password or the security code shown by Imou Life under the camera's device label.
Outside the home, connect to the home VPN before opening these cameras; a local connection failure never falls back to cloud video.
For cameras with TLS enabled, the viewer pins the camera certificate during configuration and provides the encrypted stream to the existing player through an authenticated loopback connection.
One camera connection supplies live video, local recording, and detection through the same loopback media broadcaster used for native iCam365 video.
Both live transports limit audio/video interleaving to 100 ms so sparse audio packets do not hold back video.
The camera remains in its Imou account with the same identity, visibility, controls, and recording history.
Movement controls and the microSD recording catalog use the account API and require Internet access and API request allowance.
When local video access is configured, microSD playback and clip saving use the local main stream with the existing camera credentials and certificate pin, without requesting a cloud video URL or consuming Imou video traffic.
Local microSD playback uses the shared timeline, seeking, pause, sound, photos, and clip saving controls, with speeds of 1x, 2x, and 4x.
The camera delivers recorded media ahead of playback into a bounded 256 MiB player cache; available network throughput still limits accelerated playback.
Camera playback without a configured local connection continues to use the cloud video allowance.
Local continuous recording uses the global recording setting and does not consume Imou video traffic.
Use the account's submenu under **Cameras** to edit its region or recording choice, or remove the account and its keyring secret.
Privacy mode is preserved: a masked camera displays its state and does not open a video connection.
Use **Refresh camera list** after changing privacy mode in Imou Life or adding a camera.
The **Cameras** submenu lists O-KAM cameras by account and RTSP, Imou, or configured native iCam365 cameras by name and source.
The camera menus list cameras alphabetically, ignoring accents and case and ordering numbers naturally; the video arrangement keeps its own order.
Each checkbox independently shows or hides its camera, and the choice is remembered across application restarts.
Checked cameras appear together in a grid; all cameras are checked by default.
Unchecking a camera stops its live connection, local recording, and local detection, while the other checked feeds continue.
All cameras can be unchecked to pause viewing and recording.
The previous single-camera or all-camera choice is preserved when migrating existing settings.
The submenu can also remove the selected local camera.
Use **Camera layout > Side by side** or **Stacked** to place the feeds horizontally or vertically; the layout choice is remembered.
Use **Camera layout > Grid 2 × 2** for two columns and at least two rows, with empty cells transparent to the desktop.
With three cameras, the fourth cell stays empty; additional cameras extend the grid by rows.
Adjacent empty cells form one transparent area without separators.
Full-screen view displays empty cells on a black background; leaving full screen restores their transparency.
In full screen, the grid view arranges the cameras as a mosaic of different 16:9 sizes that fills a landscape screen with almost no black border; the first cameras in the order take the larger tiles, and camera counts without a clean fill keep the uniform grid.
A window docked to the screen edges (half or quarter tile) or maximized uses the same mosaic, computed for its own video area; when that shape has no clean fill, the nearest standard shape within 15 % is used.
In a docked window, each video whose pane is within 15 % of 16:9 fills it by trimming its edges instead of showing black bars, in live view and playback.
When a docked shape is farther from its videos, as with four cameras in a half of the screen, Camera Viewer leaves the tile one second after the window settles and resizes it to its videos against the same screen edges; the window keeps the docked camera order until it is moved or resized.
The resized window is at most half the work area wide, so a top or bottom half gives the same window as a left or right half, even when it then extends past the middle of the screen.
A maximized window keeps its size.
When the window is docked wide or tall, the camera layout adapts to its available shape and returns to the saved choice when undocked.
Use **Camera profiles > Save current view...** to name the checked cameras, their order, and the camera layout.
Choosing a saved profile restores that selection, order, and layout; the profile matching the current view is checked.
Saving under an existing name, ignoring case, replaces that profile, and **Remove profile** deletes one.
Cameras removed since a profile was saved are ignored when it is applied.
The grid keeps its saved layout when docked.
Use **Secondary stream cameras** to check the cameras that use their secondary stream while the window is hidden or minimized: 640 × 360 for O-KAM and native iCam365 cameras, and the secondary stream of Imou Life account cameras, displayed in 16:9.
Checked cameras switch to their main stream as soon as the window is displayed, and unchecked cameras always use it.
O-KAM and native iCam365 sessions change stream without reconnecting; Imou Life cameras reopen their video on the other stream.
Continuous recording stores the displayed stream, and a recording segment ends when the stream changes, so each segment has a single video format.
Without continuous recording, Camera Viewer closes playback, its live connections, and microSD detection checks 30 seconds after the window is hidden or minimized, and reopens live video and these checks as soon as the window is displayed.
Use **Standby while a computer is on...** to enter the host name or IP address of another computer.
While that computer answers the system `ping` command, Camera Viewer closes its live connections, recordings, local detection, and microSD detection checks, and each video displays the standby state; the window and its layout stay in place.
The address is checked every ten seconds; connections reopen after three consecutive checks without an answer, and at startup they wait for the first check.
Playback opened from a camera pane remains available during standby, and an empty address turns standby off.
Use **Forced night vision > camera...** to keep an Imou camera with local video access in black-and-white night vision every day between two times, for example from 18:00 until 08:00, so that lamps or a television cannot make it switch repeatedly between color and infrared.
Outside these hours, the camera returns to its automatic day and night switching.
Camera Viewer switches it to color just before automatic switching, because the camera keeps night vision in daylight when automatic switching starts from forced black and white.
Camera Viewer applies the schedule while it is running, through the camera's Dahua configuration service on TCP port 37777 with the local video access username and device password, and checks it again every 15 minutes.
The camera keeps the last applied mode while Camera Viewer is closed; unchecking the schedule returns it to automatic switching.
This configuration service is not encrypted, even on cameras with TLS video: the password itself is not sent, but a challenge response derived from it crosses the network, so use the schedule only on the home network or through the home VPN.
Camera videos appear without names, title bars, borders, or gaps between their panes.
Embedded video players synchronize with their pane size after mapping and resizing, while preserving the selected zoom and pan.
With multiple cameras displayed, drag one video onto another with the left mouse button to exchange their positions; the order is remembered without restarting either stream.
Full screen keeps its own order, starting from the windowed one: exchanging videos in full screen leaves the windowed arrangement unchanged, and each mode shows its own arrangement when the window enters or leaves full screen.
A docked window also keeps its own order, starting from the full-screen one.
A camera profile applied in full screen sets the full-screen order.
The same gesture works during playback.
While a video is zoomed, during live view or playback, drag it with the left or right mouse button to move the visible area; zoom out completely to exchange videos again.
Use the right mouse button to move a supported camera while multiple cameras are displayed.
The camera panes share the available space equally in a side-by-side layout.
Each camera has its own local playback, photo, recording, and zoom controls.
Double-click a live or playback video to enter or leave full-screen view.
Full-screen view centers the videos vertically when the screen leaves space above or below them.
In full-screen view, the mouse pointer disappears after two seconds without movement and reappears as soon as the mouse moves.
With several cameras displayed, moving the pointer over a video shows a small button in its top-right corner that displays that camera alone in full-screen view; the same button returns to all the cameras, and a double-click leaves full-screen view.
The button disappears two seconds after the pointer stops moving, and the other cameras stay connected while one camera is displayed alone.
With multiple cameras displayed, drag a video up or down to place the videos at the top, center, or bottom; they move to the nearest position while dragging and stay there when released.
Dropping the video on another camera exchanges them instead and keeps the previous vertical position.
The vertical position is remembered for each camera layout and set of displayed cameras, regardless of their order.
Control overlays use the same width and height for equal-sized live videos, with spacing and button widths adapting to fit inside each video.
All panes use the same inline movement panel and translucent controls, with directions and saved positions shown according to the connected camera's capabilities.
Compatible RTSP panes also have sound and vertical tilt, native iCam365 panes have pan-and-tilt and their camera's saved positions, and O-KAM panes have pan-and-tilt, saved positions, and light when supported.
On O-KAM cameras with a guard position, the guard position is shown in blue among the saved positions: double-click a saved position to make it the guard position, and double-click the blue position to disable the guard position.
The camera returns to its guard position after it stays idle; without a guard position, it stays where it was last moved.
With guard positions available, a single click on a saved position moves the camera once the double-click delay has passed.
The patrol button of an O-KAM pane moves the camera back and forth between its saved positions, for example 1, 2, 3, 4, 5, 4, 3, 2, with one step every 8 seconds.
The patrol choice is remembered per camera on this computer, and the patrol runs only while Camera Viewer keeps that camera connected.
A manual movement pauses the patrol for 30 seconds.
When the patrol starts on a camera in smart night vision, which lights its white light on every movement, Camera Viewer switches it to black-and-white infrared night vision and returns it to smart night vision when the patrol stops, even after a restart; a camera in another night vision mode is left unchanged.
Setting `movement/patrol_night_vision` to false leaves night vision unchanged during patrols.
When local detection is on, a person or animal moving while the camera is still keeps it on that position until 10 seconds after the movement, for at most 2 minutes.
The correction button of an O-KAM pane makes the camera recalibrate its pan and tilt, which takes about 20 seconds, then returns it to the saved position last recalled by Camera Viewer; other movements wait until the correction ends.
When local detection is on, each saved position recalled by Camera Viewer is checked once the image stays still: it is compared with a reference image of that position, kept separately for color and infrared views in `~/.cache/okam-linux/positions`.
The first still image of a position becomes its reference.
An image that still differs after 12 seconds triggers a position correction, a return to the saved position, and a new reference image; a camera is corrected automatically at most once every 30 minutes.
A patrol stays on a position while its image is being confirmed.
While an O-KAM camera is connected, Camera Viewer sets its clock to this computer's time, like the official app does on each connection, whenever the camera's time stamp drifts by 3 seconds or more; setting `clock/sync_okam` to false leaves the camera clock unchanged.
For Imou cameras with local video access, Camera Viewer checks the clock at startup and every 15 minutes through the camera's local address and device password, and sets it to this computer's time when it is off by one second or more; a difference of 30 minutes or more, such as another time zone, is left unchanged, and setting `clock/sync_imou` to false disables the check.
Compatible iCam365 camera panes have a bulb button that switches white light between On and Automatic.
Local playback stays in that camera's video pane and uses the same controls and timeline as camera microSD playback, with the kept recordings, pause, seeking, speeds up to 8x, sound, photo, saved clips, and full-screen controls; **LIVE** returns to the camera stream.
For an O-KAM, Imou Life account, or native iCam365 pane, the playback button offers the camera's microSD recordings and its local 24-hour recordings.
Playback and tray menus use light text on dark backgrounds, including selected and disabled items.
Selecting O-KAM microSD playback makes that camera the selected pane while the other live feed remains visible.
Any playback returns its pane to the live stream after five minutes without mouse or keyboard input on its video or controls, unless a camera recording is still being downloaded; the `replay/return_to_live_seconds` setting changes that delay, and 0 keeps playback open.
Imou and native iCam365 microSD playback stays in its camera pane while the other live feeds continue.
The other camera views reconnect independently.
Click either video to show or hide its own control bar; the bars are hidden initially and close within five seconds once the pointer is no longer on them, so they stay open while the timeline is scrolled or dragged.
Keep only one camera checked to display one video.
Use **Refresh camera list** there after adding a camera to an existing account.
Later launches show the video with controls available on click.
Run `.venv/bin/python app.py --forget-account` to remove all saved O-KAM accounts.

The tested TERUHAL QW55 can provide video and sound at `rtsp://<camera-LAN-address>:8001/0/av0`.
Select TCP transport for this model.
Give the camera a stable LAN address so the saved URL remains valid.
For RTSP cameras, live view, photo, local video and audio recording, continuous recording, and playback of local recordings are available when the configured stream carries audio.
The live sound choice is saved per RTSP camera and restored after a stream reconnect or application restart.
RTSP live sound is amplified in the player to make low-level camera microphones audible; the saved recording keeps the original audio.
RTSP live view and local playback apply noise reduction in the player; saved recordings retain the original camera stream.
When the camera exposes the TAS-Tech local white light endpoint, the bulb button switches between On and Automatic.
When the camera exposes the TAS-Tech local tilt endpoint, the PTZ control appears after the live stream starts and offers short Up and Down movements; a vertical mouse drag also moves the camera.
The tested TERUHAL QW55 accepts these movements on its local HTTP service at port 8001.
On the tested camera, the local endpoint acknowledged horizontal commands without moving the image and exposed no verified saved-position command; the iCam365 mobile app uses its proprietary P2P protocol for these controls.
iCam365 microSD playback and talkback microphone are unavailable through this RTSP connection; local people and animal detection uses the continuous recording.
An RTSP URL is reachable outside the home only when the computer has a secure route to the camera's LAN, such as a VPN; the iCam365 account relay is not integrated.

For a TERUHAL QW55 whose RTSP service is unavailable, Camera Viewer can use its authenticated iCam365 CS2/PPCS connection.
The native connection was verified with HEVC video at 2304 × 1296 and 8 frames per second, plus G.711 A-law audio at 8 kHz.
Add the camera as an RTSP camera, then import a device-list detail response obtained from your authenticated iCam365 account:

```sh
.venv/bin/python icam365.py --device-response /path/to/device-response.json --camera-name Entrance
```

The response must contain exactly one device with `p2p_id`, `p2p_platform`, and `password` fields.
Connection parameters are stored in `~/.config/camera-viewer/icam365.json` with owner-only permissions and associated with the saved camera ID.
The camera credential can change: importing only a device response retains a static credential.
To fetch its current value before each native connection, also pass `--cloud-session /path/to/session.json` when importing.
The private session JSON contains `origin` (`https://api-we01.tange365.com`), `token`, `appid`, `uuid`, and the Android request metadata in `query`.
The session must identify the imported device and is saved in the same owner-only configuration file.
If the account service is unavailable, the viewer tries the saved camera credential; a rejected credential then displays the account-session error.
For an account that signs in with a username and password, run `icam365.py --sign-in <account> --camera-name Entrance` once; it prompts for the password, stores it in the desktop keyring, and records the account in the connection file.
The viewer then renews the account session on its own whenever the stored one expires, so the credential stays valid without a phone.
Pass `--area-code` when the account's phone number uses a code other than `33`.
An account that signs in only through a third-party identity provider cannot use `--sign-in`; import a renewed authenticated session instead when its token expires.
After restarting the viewer, that camera uses its native transport for live view and local recordings; the phone is not needed.
One native session supplies all local consumers, with ordered packets, acknowledgements, bounded retries, and explicit video/audio stop commands before disconnecting.
Each missing packet has an eight-second recovery window; recovering a gap starts a fresh window for the next missing packet while duplicate packets keep the current deadline.
Incoming datagrams are acknowledged immediately.
Camera readiness is acknowledged during connection setup and repeated readiness or punch messages are answered during streaming.
Closing a native session waits up to five seconds for video/audio stop acknowledgements despite media gaps, and closes all punched endpoints even after an unsuccessful connection attempt.
A loopback-only HTTP stream feeds the existing player and recording UI, preserving the original HEVC video while converting A-law audio to AAC for the local stream.
Audio is resampled against the live timestamps so differences in the camera's audio clock do not accumulate playback delay.
The native muxer keeps AAC priming timestamps within the current stream timeline.
The native connection supports the On/Automatic light control, short directional motor pulses, and horizontal or vertical mouse dragging.
The camera's saved positions are retrieved over its native connection, displayed with their saved names in tooltips, and recalled with their original position coordinates and identifiers.
Local people and animal detection is available with the native iCam365 connection and continuous recording.
Directory lookup and a direct native connection were verified locally; the relay path outside the home remains unverified.
The native connection also lists and plays the camera's microSD recordings, one day at a time, with motion and detection recordings in red on the timeline.
Camera playback opens a separate native session, so live view, continuous recording, and local detection keep running.
The original HEVC video keeps the camera's frame times and reaches the player with A-law sound converted to AAC through a loopback-only MPEG-TS stream; the player waits for 1.5 seconds of recording before playing and after a network pause.
Each seek ends the current camera transfer and starts a new one on another channel, so frames still on the way from the previous position never mix with the new one.
Pause stops the camera transfer, and playing again resumes at the paused image.
When the camera reports faster playback, the speed button offers 2x; accelerated playback is silent.
Playback continues from one recording file to the next and ends after ten seconds without video, such as at the end of the card.
The download button saves the current camera recording as a Matroska file with its original frame times through another native session, at up to twice its real pace.
Talkback is unavailable.

The Imou form uses the [Dahua main-stream RTSP path](https://www.dahuasecurity.com/asset/upload/download/DS-PSD8802-A180_Operation_Manual__201709251.pdf) `/cam/realmonitor?channel=<channel>&subtype=0` and TCP port 554 by default.
The camera must expose that RTSP stream on the local network; model support depends on the camera and its settings.
Use the camera's device password or safety code, which may differ from the Imou Life account password.
Local Imou cameras have the RTSP live-view and local recording controls described above.
This local connection uses local recording playback; the Imou Life account connection provides camera microSD playback and supported remote movement.
Talkback is unavailable in the viewer.
For access away from the camera's network, the computer needs a route to its local IP address, such as a VPN.

Use **Add camera > V380 camera...** to add a V380 camera over its local protocol on TCP port 8800, without the phone.
The form discovers the V380 cameras on the local network and asks for the camera name, username, and device password set in the V380 Pro app.
The viewer authenticates with the AES-based V380 handshake, decrypts the camera's HEVC video and G.711 audio, and feeds the existing player and recording through a loopback-only MPEG-TS stream, so the phone and the vendor cloud are not needed.
A multi-lens V380 camera that stacks its lenses into one tall frame is shown as one 16:9 pane per lens, named with a trailing number, all sharing a single camera connection; one continuous recording of the full frame covers every lens and is made by the lowest-numbered lens on display, so hiding the first lens keeps the recording and detection running; a lens whose connection restarts keeps that role for 30 seconds, so a short reconnection does not move the recording to another lens.
The white light and short directional pan and tilt use the shared controls, and a vertical or horizontal mouse drag moves the camera.
Local people and animal detection is available and enabled by default for V380 cameras; a single detector covers every lens, which it sees side by side in a 2 × 2 grid at their own proportions, with the motion threshold applied per lens.
The V380 camera's own microSD recordings are not played in the viewer; its local 24-hour recordings use the continuous recording on this computer.
A V380 camera accepts a single stream client: a second simultaneous login makes the camera drop both connections.
With a `relay_url` (an `rtsp://` address on the local network, such as a mediamtx server) in the camera's entry of `~/.config/camera-viewer/v380.json`, the viewer that holds the camera connection also publishes each lens as 640 × 360 H.264 at 12 fps to `<relay_url>1`, `<relay_url>2` and `<relay_url>3`, so other screens can watch the camera without logging in to it.
The three relayed lenses are encoded on the computer's Intel graphics through VAAPI when a render node in `/dev/dri` passes a short encoding test at startup, which keeps the processor free; the viewer returns to software encoding by itself when the hardware relay cannot stay up, and `CAMERA_VIEWER_VAAPI_DEVICE` selects another render node or, set to `off`, keeps everything in software.
For access away from the camera's network, the computer needs a route to its local IP address, such as a VPN.

With `{"url": "srt://<host>:<port>/<path>/", "user": "<user>", "password": "<password>"}` in `~/.config/camera-viewer/relay.json` (mode 600, an `srt://` address on the local network such as a mediamtx server, and the account allowed to publish there), every other camera is published there while the viewer displays it, under `<path>/` followed by its name in lowercase ASCII (`Entrée` becomes `cams/entree`).
The V380 relay signs in with the same account; logs name the published path, never the password.
ffmpeg only takes its output address as an argument, so the password is visible in the relay processes' command line to the other accounts of the computer, unless `/proc` is mounted with `hidepid=2`; such an account could at worst publish a fake camera stream to the server.
The video is copied without re-encoding into MPEG-TS over SRT, which carries the camera's own H.264 or H.265 parameter sets: RTSP publishing would put them in the SDP, where several cameras repeat them with trailing zero bytes that mediamtx refuses.
Hiding the window to the tray, or replacing a live view with a replay, stops that camera's relay; a relay that fails is restarted after 5 s, then up to 5 minutes while it keeps failing.

Each camera keeps its 16:9 ratio in single-camera and multi-camera views, including when the window is resized.
Connection state, playback loading, and errors appear over the affected video.
Click the video to show or hide the translucent control bar.
Live video starts automatically, and the viewer reconnects by itself after a network or transport interruption.
When an O-KAM account service cannot be reached, for example while the network is still starting, the viewer searches that account's cameras again after 2 seconds, then at doubling intervals of up to 30 seconds, while the other cameras keep playing.
RTSP and native iCam365 live views stay close to real time: when received video waits in the player, playback runs up to 1.5 times faster until only the buffer covering the camera's network pauses of the last twelve seconds remains.
A muted camera plays without its audio track, so its picture follows the computer clock instead of the camera's audio clock; turning the sound on plays picture and sound in sync through a 0.2-second audio buffer.
RTSP and native iCam365 live views return to live video when playback accumulates at least six seconds of additional delay for three seconds, or stops advancing for ten seconds.
The delay is measured against monotonic elapsed time and the fastest observed playback position, independently of the camera's displayed clock and initial connection delay.
When at least one second of received video is waiting in the player, only the player reopens the live stream: the camera connection, continuous recording, and local detection keep running, and the last image stays visible until the live image arrives.
This applies to native iCam365 cameras, Imou Life cameras with local video access, and RTSP cameras added by address.
Without waiting video, for the other cameras, or when the reopened player still does not advance, the viewer reconnects.
Reconnecting closes the current recording segment and starts a fresh transport, player, and continuous recording segment.
An O-KAM camera closes a live session that sends it no request for two minutes; the viewer requests the camera status every 45 seconds to keep each O-KAM live session open.
O-KAM live views reconnect when frames arrive at least six seconds after the capture time stamped on them for three seconds.
O-KAM video reaches its player through a queue of 32 frames; while the player does not read it, further frames are left out of the display until the next keyframe, and the camera session, recordings, and local detection continue.
O-KAM video packets are acknowledged in encrypted groups, at most 10 ms after reception and 32 packets at a time, which limits the traffic sent to the camera and the packets it repeats on a weak Wi-Fi link.
Each video keeps its last decoded camera image during reconnection and replaces it when the new player has a frame.
The connection message identifies this paused image; changing or stopping a camera clears it.
Use **Full screen** to expand the viewer.
**Photo** saves a picture and **Record** saves the live video as a Matroska file in `Pictures/O-KAM Linux`.
The existing media and settings paths retain their O-KAM Linux names so earlier recordings and account settings remain available.
A counter at the top of the video shows the recording duration.
For O-KAM cameras, use **Sound** to listen to or silence the camera microphone, and the bulb button to switch the camera's white light.
The magnifier buttons and the mouse wheel zoom the picture locally; the wheel keeps the point under the pointer in place.
For O-KAM cameras, the arrow buttons send short pan and tilt pulses to the camera.
For O-KAM cameras, drag the video horizontally or vertically with the right mouse button to move it by up to four short pulses; the left button also moves the camera when only one camera is displayed.
For O-KAM cameras, **Preset 1** through **Preset 5** recall its saved positions.
For O-KAM cameras, the correction button recalibrates the camera position and returns to the last recalled saved position.
For compatible iCam365 cameras, **PTZ** offers the movements available through the connected transport: Up and Down over the local HTTP endpoint, or pan-and-tilt and saved positions over the native connection.

The title bar provides the desktop's minimize, maximize, and close buttons, and the window remains available from the taskbar, whose button minimizes the active window and restores it.
Video controls are attached to the main window, so minimizing it while they are shown hands the keyboard focus to another application.
The application and desktop launcher share the `camera-viewer` identity so the taskbar uses the Camera Viewer icon.
When the desktop provides a notification area, Camera Viewer also shows an icon there.
Click the icon to show or hide the window, or open its menu for recent detections, camera selection, layout, stream choice, standby, camera setup, recording, and local detection settings.
Playback and camera controls are available in each camera's video pane.
Opening Camera Viewer again from the application menu shows the running instance instead of starting a second one.
Closing the window hides it and returns every pane from playback to live video; live video keeps running in the background so continuous recording and detection checks continue.
Clicking the tray icon brings a window behind other applications to the front; clicking it while Camera Viewer is active hides it.
Camera selection, connection retries, and account errors preserve the window's visibility, minimization, and focus.
Video controls and status messages remain hidden while Camera Viewer is behind another application, minimized, or hidden; current messages reappear when its window becomes active.
The tray menu enables local detection of people and animals while continuous recording is on.
**Detections...** in the tray menu opens a window with every stored detection, newest first and grouped by day, each shown as the analyzed image with the detected people or animals outlined, its time, camera, and type.
Each camera button at the top switches that camera on or off, so several cameras can be shown together, and **All cameras** shows them all again; scrolling down loads the previous days, and a new detection appears at once while the window is open.
The window opens above a full-screen viewer, which comes back in front when a detection is played.
Clicking a detection, or pressing Enter on it, plays its whole excerpt in its camera pane, whatever its age; the Previous and Next buttons then move through that day's detections.
An excerpt older than both the last 24 hours and the kept recordings stops on its last image, and the Play button plays it again from its beginning.
When its camera is not displayed, the excerpt opens in the desktop's default video player instead, so the camera selection does not change.
Desktop notifications for detections are off; setting `detections/notifications` to true in `~/.config/O-KAM Linux/O-KAM Linux.conf` turns them on.
Use **Local detection cameras** to enable or disable analysis and notifications independently for each camera.
The global detection switch preserves these camera choices; disabling a camera's detection keeps its video and continuous recording running.
It analyzes one 640 × 360 frame per second with the SHA-256-verified OpenCV Zoo YOLOX-s model and confirms an event when the same object appears twice within two seconds.
The camera's video is decoded for that one frame on the computer's Intel graphics through VAAPI when a render node passes the same test as the V380 relay, which is where most of this feature's own processor time used to go: the three feeds of this installation cost 23 seconds of processor time per minute of video in software and 11 seconds on the graphics, for the same sampled frames, and what remains is the three-lens camera's crop and grid.
Only the decoding moves; the lens crop, the grid and the scaler keep running on the processor once a second, so the analyzed image is unchanged, and a computer without a usable render node decodes every feed in software exactly as before, which `CAMERA_VIEWER_VAAPI_DEVICE` set to `off` also forces.
The model runs only when the frame, blurred in grayscale, differs from the camera's last analyzed frame over a minimum area, or when that analysis saw a possible person or animal below the detection threshold; otherwise the frame reuses that analysis's detections.
The minimum area is 0.2 % of the frame; `detections/motion_area_percent/<camera ID>` in `~/.config/O-KAM Linux/O-KAM Linux.conf` sets another percentage for one camera, read when its connection starts.
An event lasts as long as the person or animal is seen, and movement that resumes within 30 seconds, or a camera that reconnects, continues the same event; after 10 minutes the excerpt is saved and the next one starts.
A person shape confirms an event only after its position or size changes, so motionless scenery that resembles a person is ignored.
Cats, dogs, and birds recognized by the model are reported as animals without naming the species, because dark animals in infrared images are often confused.
Event excerpts include up to 10 seconds before the detected passage and 30 seconds after it, so they appear 30 to 45 seconds after the last movement, plus about a quarter of their length for encoding, and are stored without audio in `Videos/O-KAM Linux/Detections`, using the system's configured Videos folder.
Setting `detections/seconds_after_movement` in `~/.config/O-KAM Linux/O-KAM Linux.conf` changes these 30 seconds, for both the end of the event and the excerpt, at the next start; 3 gives the short excerpts of earlier versions.
Excerpts are cut to 1280 pixels wide at 15 frames per second and are encoded on the computer's Intel graphics through VAAPI when a render node passes the same encoding test as the V380 relay, which halves the processor time an export costs; an export that the graphics cannot encode is cut again in software, so it never fails for that reason, and `CAMERA_VIEWER_VAAPI_DEVICE` set to `off` keeps every export on the processor.
Each excerpt embeds, as its `cover_land.jpg` Matroska cover, the analyzed frame with the highest detection score, with the detected people or animals outlined.
File managers that use embedded covers, such as Dolphin, show this image as the excerpt's thumbnail instead of the first frame.
When the analyzed frame is unavailable, such as for a detection recovered after an interruption, the cover comes from the excerpt at the middle of the detected passage.
At startup, excerpts listed in the day folders' metadata without a cover receive one in the background; other folders are left unchanged.
The `Detections` folder groups excerpts by day in `YYYY-MM-DD` folders, then in `animal` and `person` folders, then in one folder per camera; clips with both types use the `animal_person` folder, and each clip name starts with its type and camera name.
The lenses of a multi-lens V380 camera share one camera folder, and existing excerpts are moved into their camera folder when Camera Viewer starts.
Each day folder also contains a hidden `.metadata` folder describing its detections for the playback timeline.
Local detections appear in red on the local playback timeline, and its Previous and Next buttons jump between detected passages, playing each excerpt from its beginning.
When notifications are on, clicking a local detection notification plays that notification's excerpt in its camera pane, including when the viewer was hidden in the notification area.
Detection notifications are sent to the desktop notification service with a click action, and fall back to the notification area message when that service is unavailable.
Local detection clips and metadata are kept until deleted manually; the playback timeline shows detections from the last 24 hours and from the whole period of the kept recordings, plus the day of an older detection opened from the **Detections** window, and turning off continuous recording pauses local analysis.

For O-KAM cameras, **Camera recordings** in the playback menu switches the window to the recordings stored on the camera's microSD card, and **LIVE** returns to live video.
In playback, the control bar shows a timeline with continuous recording in blue and detections in red; drag it or click a time to play from there, and use the wheel or the magnifier buttons to show a shorter or longer period.
Playback starts while the recording is still loading, with sound, pause, and speeds up to 8x.
The picture button saves the current image, and the download button saves the loaded recording as a Matroska file.
Clicking a microSD detection notification opens that camera's playback at the detection, selecting the camera first when another one is selected.

Every minute, Camera Viewer checks the selected O-KAM camera's microSD card for new detection recordings and, when notifications are on, shows a desktop notification with the time of the latest one.
The check uses the live connection.

Camera Viewer records every checked live camera continuously on this computer, in ten-minute Matroska files in the desktop's `Videos/O-KAM Linux/Continuous` folder, and keeps the latest 24 recorded hours of each camera.
Time without recording does not count: a camera that was off or unreachable keeps its last 24 recorded hours, and its oldest files are deleted only as new ones replace them.
The recordings of a renamed or removed camera stay in the folder until deleted manually.
This keeps a copy of the last recorded day even if the camera and its microSD card are taken, as long as the computer and the application are running.
The tray menu switches continuous recording on or off and opens the recordings folder.
If a camera's recording process stops, that camera's recording restarts after five seconds; only the tray menu changes the continuous recording setting.
A segment interrupted by a crash or power loss is recovered at the next start.
The first check only records the latest existing detection, so older events are not announced.

If the O-KAM account service omits the camera credential, the application reads a camera-specific secret from the desktop keyring under the attributes `application=okam-linux`, `camera=<camera UID>`.
The account password and camera credential are never embedded in the source code.

Battery cameras may need several seconds to wake before video appears.
Two-way audio is not implemented because the official SDK does not fully document the talk stream.
The application never sends siren or alarm commands.

The application writes a log to `~/.cache/okam-linux/okam-linux.log`.

## Camera password

The application fetches the camera's local password from the O-KAM account automatically.
If the camera rejects the connection, `.venv/bin/python app.py --camera-password` prints the password the account returns for each camera.

## Source and limits

The transport submodule is pinned to commit `eeb3e67d11a83a02ba1f408fde8df1ca73218037` of [O-KAM Native Bridge](https://github.com/oleandor/okam-ha-native), whose code is licensed under MIT.
The official O-KAM account and wake services remain necessary for camera discovery and wake-up.
The Jardin camera's live H.264 stream, short directional movement, mouse dragging, camera sound, saved position recall, recording, and white light were verified on this computer.
