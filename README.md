# SwitchBot AI Art Frame Christmas countdown for Home Assistant

Every night in December, Home Assistant updates two SwitchBot AI Art Frames on its own:

- **Big frame:** an advent tree that gets one more ornament each night (day 1 to day 25).
- **Small frame:** a new AI picture from Gemini every night, with "N days until Christmas" written on it.

The frames hold a limited number of images (the original AI Art Frame holds 10), so the script deletes the oldest image before every upload. It never deletes the picture on screen, and it only deletes after the new image is ready.

Repo: https://github.com/This-Smart-House/SwitchBot-Frame

Video walkthrough: *[link coming]* · Blog post: *[link coming]*

## How it works

1. At 12:05 AM, Dec 1–25, the automation `art_frame_christmas_countdown` runs two scripts.
2. `art_frame_tree_today` picks `day-NN.png` for today and sends it to the big frame.
3. `art_frame_ai_countdown` asks your AI Task entity (Gemini) for a new picture, then sends it to the small frame with the countdown caption.
4. Both go through `switchbot_frame.py`, which crops the image to the frame, adds the caption, deletes the oldest image on the frame, and uploads the new one to the SwitchBot Open API as base64. No public URL is needed.
5. If an upload fails, Home Assistant creates a notification with the error. After a successful upload it checks the frame's status for up to 5 minutes, and notifies you if the frame never changes (usually because it was asleep or offline, so the picture is waiting in the SwitchBot app's album).

This doesn't use Home Assistant's SwitchBot Cloud integration. As of November 2026 that integration doesn't support the `deleteImage` command or the AI Art Frame 2. The script talks to SwitchBot's API directly, so it works on both.

## What you need

- Home Assistant with the File Editor or Studio Code Server add-on (or any way to edit `/config`).
- One or more SwitchBot AI Art Frames, set up in the SwitchBot app and connected to Wi-Fi.
- An AI image generation integration that provides an **AI Task** entity. These files use Google Gemini.

Tested on the AI Art Frame (Gen 1, 13.3" and small) and the AI Art Frame 2.

## Setup

### 1. SwitchBot token and secret

In the SwitchBot app: **Profile → Preferences → Developer Options**. Copy the token and the secret, and add them to `/config/secrets.yaml`:

```yaml
switchbot_token: "your-token"
switchbot_secret: "your-secret"
```

Treat these like passwords. They never go in this repo or in the package file.

### 2. Copy the files

| From this repo | To your Home Assistant |
|---|---|
| `scripts/switchbot_frame.py` | `/config/scripts/switchbot_frame.py` |
| `scripts/fonts/Lobster-Regular.ttf` | `/config/scripts/fonts/Lobster-Regular.ttf` |
| `packages/switchbot_frame.yaml` | `/config/packages/switchbot_frame.yaml` |
| `packages/switchbot_frame_gallery.yaml` (optional, see below) | `/config/packages/switchbot_frame_gallery.yaml` |
| `countdown/tree/day-01.png` … `day-25.png` | `/config/countdown/tree/` |
| `media/countdown/portrait_canvas_3x5.png` | `/media/countdown/portrait_canvas_3x5.png` |

If you've never used packages, add this to `configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

### 3. Device IDs

In the SwitchBot app, open each frame's settings, then **Device Info**. Your device ID is the **BLE MAC without the colons**, for example `B0:E9:FE:12:34:56` becomes `B0E9FE123456`.

In `switchbot_frame.yaml`, replace:

- `REPLACE_WITH_BIG_FRAME_ID` with the frame that shows the tree
- `REPLACE_WITH_SMALL_FRAME_ID` with the frame that shows the AI countdown

### 4. Tree images

Put 25 images named `day-01.png` … `day-25.png` in `/config/countdown/tree/`. Use 1200×1600 for the 13.3" frame.

The ready-made tree pack is in this repo at `countdown/tree/`, so it comes with **Code → Download ZIP**: drag the `countdown` folder into `/config`. Or customize the tree in [Canva](https://canva.link/6fjjevl7e8osgll) and export your own. On days outside Dec 1–25 the script falls back to `day-25.png`, so it never asks for a file that doesn't exist.

The blank `portrait_canvas_3x5.png` from step 2 is attached to every Gemini request. Gemini tends to match the shape of the image you attach, so a tall blank canvas gets you a tall picture back.

### 5. Gemini

Image generation doesn't work on Gemini's free tier (you get a `429 RESOURCE_EXHAUSTED` quota error). You need an API key from a Google project with billing turned on:

1. In Google AI Studio, create a new project (keeping it separate means your other Gemini automations stay on the free tier).
2. Turn on billing for that project and create an API key.
3. In Home Assistant: **Settings → Devices & services → Add integration → Google Gemini**, and enter the key.
4. Find the AI Task entity it created (**Settings → Entities**, search "AI Task") and put its entity ID in `switchbot_frame.yaml` in place of `ai_task.REPLACE_WITH_YOUR_AI_TASK_ENTITY`.

In my testing it cost about $0.04 per image, so under $1 for the month.

### 6. Restart and test

Restart Home Assistant, then go to **Developer Tools → Actions** and run:

```yaml
action: script.art_frame_ai_countdown
```

The small frame should start changing a few seconds after the picture is made. To test the tree with a specific day:

```yaml
action: script.art_frame_tree_today
data:
  day: 1
```

The automation only runs Dec 1–25. Its trace will show it skipping before December, and that's expected.

## After Christmas: rotate your own pictures

`packages/switchbot_frame_gallery.yaml` turns a frame into a rotating gallery of your own pictures.

1. Copy it to `/config/packages/switchbot_frame_gallery.yaml` (it uses the same `switchbot_frame.py` and secrets).
2. Put your `.png` / `.jpg` pictures in `/media/frame_gallery/`. You can upload them from **Media** in the sidebar.
3. Replace `REPLACE_WITH_FRAME_ID` with your frame's device ID, and set `size` for your frame (`480x800` for the small portrait frame, `1200x1600` for the 13.3").
4. Restart Home Assistant.

The automation `art_frame_daily_gallery` shows a new picture every morning at 6:00 AM. It skips Dec 1–25 so it doesn't fight the countdown, which means the two packages can stay installed together all year.

To run it by hand, or with your own schedule:

```yaml
action: script.art_frame_cycle_folder
data:
  device_id: AABBCCDDEEFF
  folder: /media/frame_gallery
  order: random      # or in_order
  size: 480x800
```

`in_order` goes through the folder by file name and wraps around. `random` picks a different picture each time. The script remembers where it left off in a hidden `.switchbot_frame_<device_id>.json` file in the folder, and only moves on after a successful upload. Like the countdown, it deletes the oldest image on the frame first, so a Gen 1 frame never fills up.

Flat, bold images look best. Photos work, but expect them to look a little oversaturated, more so on the Gen 1.

## Troubleshooting

The script prints one JSON line, which you can see in the script's trace (**Settings → Automations & scenes → Scripts → Art Frame: push an image → Traces**).

| What you see | What it means |
|---|---|
| `statusCode 190`, "Wrong deviceId" | The device ID is wrong. Use the BLE MAC without colons. |
| Error `7301`, "image count limit reached" | The frame is full and the delete didn't run. Check `--delete-oldest` is still in `shell_command.art_frame_upload`. |
| `429 RESOURCE_EXHAUSTED` from Gemini | Your API key's project doesn't have billing turned on. |
| `could not read switchbot_token/switchbot_secret` | The two lines are missing from `/config/secrets.yaml`. |
| `image not found` | The file isn't where the script expects it. Check the folder and file names. |
| "Art Frame didn't update" notification | SwitchBot has the picture but the frame was offline. Open the SwitchBot app and sync the frame. |
| Caption in the plain font | Check the `font` value in the trace. If it says `default (could not load …)`, the font file isn't at that path. |
| Caption off the edge | Make sure you're running the latest `switchbot_frame.py`. The trace shows its `version`. |

## Customizing

- **Art style and themes:** edit `instructions` and the theme list in `art_frame_ai_countdown`. Flat, bold art looks best on the 6-color E Ink panel. Real photos tend to look oversaturated.
- **Caption:** the `caption` variable in the same script. The font and color are set in that script's `extra` line with `--font` and `--text-color` (red, green, blue, yellow, black and white all print cleanly on Spectra 6). If the font file is missing, it falls back to the plain default font.
- **Frame size:** `--size WIDTHxHEIGHT` in `extra` (480x800 for the small portrait frame, 1200x1600 for the 13.3"). Add `--rotate 90` if your frame shows images sideways.
- **After Christmas:** use the gallery package (above), or change the Gemini prompt for the season.
- **Clean up AI images:** add `--remove-source` to the small frame's `extra` to delete each generated image from `/media/ai_task/image/` after it uploads.

## Command-line use

From the Home Assistant terminal:

```
python3 /config/scripts/switchbot_frame.py upload <device_id> <image> [--delete-oldest] [--size WxH] [--text "..."] [--rotate 90] [--remove-source]
python3 /config/scripts/switchbot_frame.py delete <device_id> [oldest|newest|random]
python3 /config/scripts/switchbot_frame.py next <device_id>
python3 /config/scripts/switchbot_frame.py status <device_id>
python3 /config/scripts/switchbot_frame.py cycle <device_id> <folder> [--random] [--delete-oldest] [--size WxH] [--text "..."] [--rotate 90]
```

## Credits

Caption font: [Lobster](https://fonts.google.com/specimen/Lobster) by Pablo Impallari, under the SIL Open Font License (`scripts/fonts/OFL.txt`).


Code written with help from Claude and tested on the frames above. SwitchBot added the `deleteImage` API command in November 2026.

Made by This Smart House.
