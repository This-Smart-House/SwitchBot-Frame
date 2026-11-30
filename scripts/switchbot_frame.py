#!/usr/bin/env python3
"""
switchbot_frame.py — push images to a SwitchBot AI Art Frame from Home Assistant.

Lives in /config/scripts/ and is called by shell_command (see switchbot_frame.yaml).
Uses only what Home Assistant already ships with (Python, PyYAML, Pillow).

Reads the SwitchBot token/secret from /config/secrets.yaml:
    switchbot_token: "..."
    switchbot_secret: "..."

Commands:
    upload <device_id> <image> [--delete-oldest] [--size 800x480] [--text "18 days until Christmas"] [--font /config/scripts/fonts/MountainsofChristmas-Bold.ttf] [--text-color red] [--rotate 90] [--remove-source]
    delete <device_id> [oldest|newest|random]
    next   <device_id>
    status <device_id>     (prints the URL of the image on screen, battery, display mode)
    cycle  <device_id> <folder> [--random] [--delete-oldest] [--size 800x480] [--text "..."] [--rotate 90]

<image> can be:
  - a file path            /config/countdown/tree/day-07.png
  - an AI Task url         /ai_task/image/2026-11-22_135203_tree_test.png?authSig=...
  - an AI Task media id    media-source://.../ai_task/image/2026-11-22_135203_tree_test.png
AI Task images are looked up in /media/ai_task/image/.

cycle picks the next image (.png/.jpg/.jpeg) from <folder>, in name order or at
random with --random, and remembers where it left off in a hidden file in that
folder (.switchbot_frame_<device_id>.json). Use it to rotate any set of pictures.

Prints one JSON line so HA can read it via response_variable (stdout).
"""

import base64
import hashlib
import hmac
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

API = "https://api.switch-bot.com/v1.1"
SECRETS = os.environ.get("SWITCHBOT_SECRETS_FILE", "/config/secrets.yaml")
AI_TASK_DIR = "/media/ai_task/image"
VERSION = "2026-11-30"
IMAGE_EXT = (".png", ".jpg", ".jpeg")


def fail(msg, code=1):
    print(json.dumps({"ok": False, "error": msg}))
    sys.exit(code)


def creds():
    token = os.environ.get("SWITCHBOT_TOKEN")
    secret = os.environ.get("SWITCHBOT_SECRET")
    if token and secret:
        return token, secret
    try:
        import yaml
        with open(SECRETS) as f:
            data = yaml.safe_load(f) or {}
        return str(data["switchbot_token"]), str(data["switchbot_secret"])
    except Exception as e:  # noqa: BLE001
        fail(f"could not read switchbot_token/switchbot_secret from {SECRETS}: {e}")


def call(method, path, body=None):
    token, secret = creds()
    t = str(int(time.time() * 1000))
    nonce = str(uuid.uuid4())
    sign = base64.b64encode(
        hmac.new(secret.encode(), (token + t + nonce).encode(), hashlib.sha256).digest()
    ).decode()
    headers = {"Authorization": token, "sign": sign, "t": t, "nonce": nonce,
               "Content-Type": "application/json; charset=utf8"}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return json.loads(raw)
        except ValueError:
            return {"statusCode": e.code, "message": raw}
    except urllib.error.URLError as e:
        fail(f"network error: {e.reason}")


def command(device_id, cmd, param="default"):
    return call("POST", f"/devices/{device_id}/commands",
                {"command": cmd, "parameter": param, "commandType": "command"})


def resolve_image(ref):
    ref = ref.split("?")[0]
    if os.path.isfile(ref):
        return ref
    candidate = os.path.join(AI_TASK_DIR, os.path.basename(ref))
    if os.path.isfile(candidate):
        return candidate
    fail(f"image not found: {ref} (also checked {candidate})")


def prepare(path, size=None, text=None, rotate=0, font_path=None, color="black"):
    """Return a JPEG data URI. Crops/resizes to `size` and adds `text` if given."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        if size or text or rotate:
            fail("Pillow not available: can't resize, rotate or add text")
        with open(path, "rb") as f:
            raw = f.read()
        mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(raw).decode()

    img = Image.open(path).convert("RGB")
    if size:
        w, h = size
        # center-crop to the target ratio, then resize
        src_ratio, dst_ratio = img.width / img.height, w / h
        if src_ratio > dst_ratio:
            new_w = int(img.height * dst_ratio)
            left = (img.width - new_w) // 2
            img = img.crop((left, 0, left + new_w, img.height))
        else:
            new_h = int(img.width / dst_ratio)
            top = (img.height - new_h) // 2
            img = img.crop((0, top, img.width, top + new_h))
        img = img.resize((w, h), Image.LANCZOS)
    if text:
        draw = ImageDraw.Draw(img)
        font, lines, line_h = fit_text(draw, text, img.width, img.height, ImageFont, font_path)
        pad = line_h // 3
        block_h = line_h * len(lines) + pad * (len(lines) - 1)
        widths = [draw.textbbox((0, 0), ln, font=font)[2] for ln in lines]
        box_w = max(widths) + pad * 2
        top = img.height - block_h - pad * 2 - img.height // 10
        left = (img.width - box_w) // 2
        draw.rectangle((left, top, left + box_w, top + block_h + pad * 2), fill="white")
        y = top + pad
        for ln, w in zip(lines, widths):
            draw.text(((img.width - w) // 2, y - draw.textbbox((0, 0), ln, font=font)[1]), ln, font=font, fill=color)
            y += line_h + pad
    if rotate:
        # for frames that don't auto-rotate: turn a portrait image onto the landscape panel
        img = img.rotate(-rotate, expand=True)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def load_font(ImageFont, font_path, size):
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except OSError:
            pass  # missing or unreadable font file: fall back to the default
    try:
        return ImageFont.load_default(size=size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def fit_text(draw, text, width, height, ImageFont, font_path=None):
    """Largest font where the text fits in 88% of the width, on at most 2 lines."""
    max_w = int(width * 0.76)  # stay inside the frame mat / safe area
    words = text.split()
    for size in range(max(20, height // 8), 15, -2):
        font = load_font(ImageFont, font_path, size)
        def w(t):
            b = draw.textbbox((0, 0), t, font=font)
            return b[2] - b[0]
        # greedy wrap
        lines, cur = [], ""
        for word in words:
            trial = (cur + " " + word).strip()
            if w(trial) <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        lines.append(cur)
        # nicer break for countdowns: "33 days" / "until Christmas"
        if len(lines) == 2 and "until" in words[1:]:
            i = words.index("until")
            lines = [" ".join(words[:i]), " ".join(words[i:])]
        if len(lines) <= 2 and all(w(ln) <= max_w for ln in lines):
            b = draw.textbbox((0, 0), "Ag", font=font)
            return font, lines, b[3] - b[1]
    return font, lines[:2], size


def parse_size(s):
    try:
        w, h = s.lower().split("x")
        return int(w), int(h)
    except ValueError:
        fail(f"bad --size '{s}', use WIDTHxHEIGHT like 800x480")


def upload(result, device_id, path, opts):
    """Prepare the image, optionally delete the oldest one on the frame, then upload."""
    size = text = None
    rotate = 0
    if "--size" in opts:
        size = parse_size(opts[opts.index("--size") + 1])
    if "--text" in opts:
        text = opts[opts.index("--text") + 1]
    if "--rotate" in opts:
        rotate = int(opts[opts.index("--rotate") + 1])
    font_path = opts[opts.index("--font") + 1] if "--font" in opts else None
    if font_path:
        # report which font was really used, so a wrong path shows up in the trace
        try:
            from PIL import ImageFont
            ImageFont.truetype(font_path, 20)
            result["font"] = font_path
        except Exception as e:
            result["font"] = f"default (could not load {font_path}: {e})"
    color = opts[opts.index("--text-color") + 1] if "--text-color" in opts else "black"
    # prepare first, so a missing/bad image never costs a deleted image on the frame
    data_uri = prepare(path, size, text, rotate, font_path, color)
    if "--delete-oldest" in opts:
        result["delete"] = command(device_id, "deleteImage", "oldest")
    result["image"] = path
    result["bytes_base64"] = len(data_uri)
    result["response"] = command(device_id, "uploadImage", {"imageBase64": data_uri})


def pick_from_folder(folder, device_id, shuffle):
    """Return (next image path, state file path) for cycle."""
    if not os.path.isdir(folder):
        fail(f"folder not found: {folder}")
    files = sorted(f for f in os.listdir(folder)
                   if f.lower().endswith(IMAGE_EXT) and not f.startswith("."))
    if not files:
        fail(f"no .png/.jpg images in {folder}")
    state_file = os.path.join(folder, f".switchbot_frame_{device_id}.json")
    last = None
    try:
        with open(state_file) as f:
            last = json.load(f).get("last")
    except (OSError, ValueError):
        pass
    if shuffle:
        import random
        choices = [f for f in files if f != last] or files
        name = random.choice(choices)
    elif last in files:
        name = files[(files.index(last) + 1) % len(files)]
    else:
        name = files[0]
    return os.path.join(folder, name), state_file


def main(argv):
    if len(argv) < 2:
        fail(__doc__.strip().splitlines()[0] + " — see usage in the file header")
    action, device_id, rest = argv[0], argv[1], argv[2:]
    result = {"ok": True, "version": VERSION, "action": action, "device_id": device_id}

    if action == "status":
        resp = call("GET", f"/devices/{device_id}/status")
        body = resp.get("body") or {}
        result["image_url"] = body.get("imageUrl")
        result["battery"] = body.get("battery")
        result["display_mode"] = body.get("displayMode")
        result["response"] = {"statusCode": resp.get("statusCode"), "message": resp.get("message")}
    elif action == "next":
        result["response"] = command(device_id, "next")
    elif action == "delete":
        which = rest[0] if rest else "oldest"
        result["response"] = command(device_id, "deleteImage", which)
    elif action == "upload":
        if not rest:
            fail("upload needs an image")
        upload(result, device_id, resolve_image(rest[0]), rest[1:])
    elif action == "cycle":
        if not rest:
            fail("cycle needs a folder")
        folder, opts = rest[0], rest[1:]
        path, state_file = pick_from_folder(folder, device_id, "--random" in opts)
        upload(result, device_id, path, opts)
        if result["response"].get("statusCode") == 100:
            # only move on once the frame actually has the picture
            try:
                with open(state_file, "w") as f:
                    json.dump({"last": os.path.basename(path)}, f)
            except OSError as e:
                result["state"] = f"could not save position: {e}"
    else:
        fail(f"unknown action '{action}'")

    resp = result.get("response", {})
    result["ok"] = resp.get("statusCode") == 100
    # --remove-source: delete an AI Task image after a successful upload, so
    # /media/ai_task/image doesn't fill up (HA keeps these files forever)
    if (action in ("upload", "cycle") and result["ok"] and "--remove-source" in rest
            and os.path.abspath(result["image"]).startswith(AI_TASK_DIR + "/")):
        try:
            os.remove(result["image"])
            result["removed_source"] = True
        except OSError as e:
            result["removed_source"] = f"failed: {e}"
    print(json.dumps(result))
    sys.exit(0 if result["ok"] else 2)


if __name__ == "__main__":
    main(sys.argv[1:])
