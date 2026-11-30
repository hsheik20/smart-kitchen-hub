# Hardware

## Status (Nov 29, 2026 — Week 3)
**Working setup (verified on the device):**
- **Board and OS:** Raspberry Pi 5, 2 GB. Raspberry Pi OS **Trixie** (Debian 13), 64-bit, labwc desktop, Python 3.13.5. With the app open: about 0.8 GiB used, 1.2 GiB available.
- **Display:** Eyoyo 7-inch 1024×600, connected by HDMI for video and USB for touch. The panel identifies itself as **MPI7010**; the touch controller is "QDtech MPI5001". The app runs as a maximized window, with a 1024×564 app area below the Raspberry Pi taskbar (ADR-033).
- **Touch and keyboard:** touch mouse-emulation turned off in `~/.config/labwc/rc.xml`, and the on-screen keyboard (squeekboard) set to Autodetect. Without these, swipes didn't scroll and the keyboard never appeared. Setup: [device/README.md](../device/README.md).
- **Camera:** Arducam IMX708, detected as `imx708` through `dtoverlay=imx708,cam0` with `camera_auto_detect=0` in `/boot/firmware/config.txt` (Week 2 setup, unchanged). rpicam-apps 1.13.0, libcamera 0.7.2.
  - **In the app:** the Scan screen's **Take photo** runs `rpicam-still` at 1536×864 (the sensor's fast binned mode), quality 85, with a 1.5 s settle for exposure, white balance and the camera's default autofocus. The JPEG is read from stdout, so no file is written (ADR-036).
  - **Speed and size:** about 1.8–1.9 s per capture, 55–90 KB.
  - **Autofocus:** forcing an extra autofocus pass (`--autofocus-on-capture`) was measured at about 5 s and left off. The owner chose to keep the current settings after testing.
- **Image quality (owner test, Nov 29):** a close-up of a Kirkland water bottle captured through the app was clear. The brand, product description and volume were readable, with minor glare. Earlier test shots in a dimly lit room came out dark, so good lighting matters.
- **Audio:** none yet. The Pi 5 has no headphone jack and no microphone is attached. The display accepts HDMI audio, but a retailer listing says the Eyoyo has no built-in speaker (still to check physically). Voice hardware options are in BACKLOG SKH-33; nothing has been bought.

**Planned physical mounting:**
- The camera is to be mounted **above the screen**, facing the counter or the item being held up, so a user can photograph ingredients while looking at the display.
- To check during mounting: the ribbon-cable length and route, the angle and distance for close-ups, and glare from overhead lights. An enclosure that hides the cables is a later goal.
- Not built yet.

**Real AI scan (Nov 29):** the owner configured the Claude adapter (M4.1 / ADR-037) on the Pi and ran genuine scans through the touchscreen app. Results are in `docs/evaluation/ai-recognition-log.md`. Simulated suggestions remain the default.

**Not done yet:** voice hardware and the enclosure/mount.

## Status (Nov 22, 2026 — Week 2)
- **Acquired and set up:** Raspberry Pi 5 running Raspberry Pi OS, a touchscreen display, and an Arducam IMX708 camera module (same IMX708 sensor family as the official Camera Module 3; the official module was the original plan).
- **Camera:** initial capture problems were traced to the camera ribbon-cable connection; after reseating/troubleshooting, the camera was detected and a test image was captured on the Pi.
- **Not done yet (as of Nov 22; app deployment, camera capture and upload were done in Week 3 — see above):** running the Smart Kitchen Hub app on the Pi touchscreen (kiosk mode, orientation), camera capture code (SKH-07), uploading images to the backend, and any ingredient recognition. The app's scan flow remains simulated.
- **To record (owner):** Pi 5 RAM size, exact display model, camera cable used, and the capture command/tool that produced the test image.

## Update (Nov 25, 2026 — owner-reported)
- Raspberry Pi 5 **2 GB**; **Eyoyo 7-inch 1024×600** touchscreen; Arducam IMX708. All three are physically operational and the camera captures JPEG images on the Pi.
- Still to record: camera cable used, the capture command that produced the test image, the Raspberry Pi OS release (`cat /etc/os-release` — current official docs describe Trixie, earlier images are Bookworm), and how the display is connected (HDMI + USB touch is typical for this kind of panel — to be confirmed). *(Nov 29: OS release and display connection recorded above; the camera cable is still to record.)*
- The app has not yet been run on the Pi. Deployment steps: [device/README.md](../device/README.md). *(Superseded: deployed Nov 25.)*

The purchase plan below is kept for reference.

# Hardware purchase plan (original, pre-purchase)

## Preferred configuration
- Raspberry Pi 5 **2GB** if overall cost dominates and browser is lightweight; **4GB** if price is acceptable for kiosk headroom
- Official Camera Module 3 (autofocus) plus **correct Raspberry Pi 5 camera adapter cable** — verify retailer bundle contents
- Official Raspberry Pi Touch Display 2 **7-inch**; includes appropriate 22-way-to-15-way display cable and GPIO power cable for Pi 5 (verify package)
- Official compatible 27W USB-C power supply
- 32GB+ quality microSD card, Pi 5 active cooling, mount/stand, possibly a longer camera cable

## Price planning (USD, not live quotes)
- Pi 5 2GB: official Oct 2026 list $77.50 (4GB official published list $110; verify retailer price)
- Camera Module 3: ~$25–35, plus any needed cable
- 7-inch Touch Display 2: official list $60
- PSU, SD, cooling, cables, mount: ~$35–65
- Estimated 2GB assembled total: about $198–238 before tax/shipping, subject to local price, stock, bundles and accessories
- 4GB variation adds $32.50 to the 2GB board, so the fully equipped total will likely approach or exceed $250 after tax and shipping.

## Do not buy duplicate cables
Touch Display 2 7-inch kits normally include display FFC, GPIO cable and screws. Camera Module 3 requires the Pi 5-compatible camera cable; check separately.

## Risks and validation
1. Verify screen orientation for a recipe reader; display is portrait-native.
2. Check enclosure clearance for camera and dual ports.
3. Avoid soldering and building custom power electronics in this project.
4. Test camera (`rpicam-still` or Picamera2) before backend linking. *(Nov 22: test image captured.)*
5. If Pi delivery delayed, demonstrate with Mac photo upload / simulator.

## Official resources
- https://www.raspberrypi.com/documentation/accessories/touch-display-2.html
- https://www.raspberrypi.com/documentation/accessories/camera-software.html
- https://www.raspberrypi.com/news/price-increases-for-2gb-raspberry-pi-4-and-raspberry-pi-5/
