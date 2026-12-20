#!/usr/bin/env python3
"""Free auto-video pipeline: script -> voice -> stock footage -> vertical video -> YouTube Shorts + Instagram Reels.

Usage:
  python main.py make [--offline]   # build out/video_*.mp4 + out/meta.json
  python main.py publish            # upload latest video to YouTube and Instagram
"""
import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import textwrap
import time
from datetime import datetime
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).parent
OUT = ROOT / "out"
TMP = ROOT / "tmp"
HISTORY = ROOT / "history.json"


def load_cfg():
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(map(str, cmd))}\n{r.stderr[-1500:]}")
    return r.stdout


# ---------------------------------------------------------------- script (Gemini free tier)
SAMPLE = {
    "title": "3 Facts You Never Knew About Honey",
    "description": "Quick facts about honey.",
    "hashtags": ["facts", "shorts", "learn"],
    "scenes": [
        {"text": "Honey never spoils. Not in a thousand years.", "keyword": "honey", "icon": "☀"},
        {"text": "Archaeologists found edible honey in ancient Egyptian tombs.", "keyword": "ancient egypt", "icon": "♛"},
        {"text": "Its low water content and acidity stop bacteria from growing.", "keyword": "science laboratory", "icon": "⚙"},
        {"text": "Bees also add an enzyme that creates a natural preservative.", "keyword": "bees", "icon": "⚡"},
        {"text": "Follow for more facts that sound fake but are true.", "keyword": "nature", "icon": "★"},
    ],
}


def gen_script(cfg, history):
    key = os.environ["GEMINI_API_KEY"]
    model = cfg.get("gemini_model", "gemini-2.5-flash")
    prompt = f"""You write scripts for viral 30-45 second vertical videos (YouTube Shorts / Instagram Reels).
Niche: {cfg['niche']}
Script language: {cfg['language']}
Tone: {cfg.get('tone', 'energetic, clear, curious')}
Do NOT repeat any of these earlier topics: {json.dumps(history[-60:])}

Rules:
- EXACTLY 13 to 15 scenes, so the video runs 40-52 seconds and NEVER over 58 seconds (each scene is spoken in about 3 seconds). Each scene "text" is ONE short spoken phrase of 6 to 8 words, punchy, no filler, so the picture changes every 3 seconds. Together the scenes read as one continuous spoken script.
- STORY STRUCTURE: tell it as one clear, logical cause-and-effect story, never a list of random facts. Order: hook, setup (who/what and why it matters), the problem, escalation (it gets worse), the twist or turning point, the payoff or lesson. Every sentence must follow logically from the one before it ("so", "but", "because"). Use real, verifiable people, companies and numbers only. If you are not certain of a figure, leave it out.
- Scene 1 is the HOOK (max 10 words) and must be a PATTERN INTERRUPT in the first 2 seconds: a shocking claim, a surprising number, a "you've been told wrong" statement, or a question the viewer must hear the answer to. Never start with "Did you know", "Today" or "In this video". Open a curiosity gap, and do not give the answer until the last third.
- Keep tension: each scene should make the viewer want the next one (use phrases like "but here's the twist", "and it gets worse", "the real reason is").
- Second-to-last scene delivers the payoff answer. The LAST scene is a loop-friendly ending that ties back to the hook, plus one question for the comments (people reply, which boosts reach), then a short follow line.
- Title: max 60 chars, curiosity-driven, with a number or a strong emotion word, no clickbait lies, never all caps.
- Only state facts you are certain are true. No guarantees, no investment/medical advice.
 - "visual" is the picture we DRAW for the scene, one of: "stat" (a big animated number or short fact: fill "big" max 9 characters such as "$440M", "45 min", "1 in 3", "2001" and "small" max 32 characters explaining it), "chart" (bars that rise or fall: fill "values" with 4 to 6 numbers that really show the trend, and "small" as the label), "words" (one or two huge key words: fill "big" max 14 characters, e.g. "THE TYPO", "BANKRUPT"), or "icon" (a glowing symbol for an abstract idea). Use a stat or chart whenever the scene contains a real number. Never use the same visual twice in a row. Scene 1 is "words" or "stat".
 - "icon" is ONE symbol copied exactly from this list that best matches the scene: \u26a1 shock/speed/energy, \u2602 insurance/protection, \u2708 travel/airline, \u260e phone call, \u2696 law/court/judge, \u26a0 warning/scam/risk, \u2620 collapse/danger/death, \u231b time/deadline, \u265b power/king/empire, \u2709 letter/message, \u2693 ships/trade, \u2600 growth/hope, \u2601 uncertainty, \u2744 freeze/cold, \u2615 daily life, \u2702 cut/loss, \u270e contract/signature, \u2699 factory/process, \u2302 bank/house/building, \u265e strategy/plan, \u2605 success/fame, \u2665 trust/love, \u2622 crisis, \u2694 rivalry/war, \u2713 solved/true, \u2717 failed/false, $ \u20ac \u20b9 money, % interest/percent. Use a different icon in each scene when possible.
 - "keyword" is a 1-3 word ENGLISH search term for stock footage of the literal THING shown in that scene: a concrete filmable noun (e.g. "stock market trading floor", "bank building", "cash money", "courtroom", "factory assembly line", "city skyline night", "airport", "diamond jewelry"). Never abstract words like "success", "twist" or "lesson"; never repeat the same keyword in two scenes.
- title per the rules above. description max 300 chars. hashtags: 5-8 words without the # sign.
Return JSON: {{"title": str, "description": str, "hashtags": [str], "scenes": [{{"text": str, "keyword": str, "icon": str, "visual": "stat" or "chart" or "words" or "icon", "big": str, "small": str, "values": [number]}}]}}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = requests.post(
        url,
        params={"key": key},
        json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0},
        },
        timeout=90,
    )
    r.raise_for_status()
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    data = json.loads(text)
    assert data["scenes"], "no scenes returned"
    return data


# ---------------------------------------------------------------- voice (edge-tts, free)
async def _tts(text, voice, rate, path):
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    words = []
    with open(path, "wb") as fh:
        async for ch in comm.stream():
            if ch["type"] == "audio":
                fh.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                words.append((ch["text"], ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7))
    return words


def make_voice(text, cfg, path, offline):
    """Writes the audio file and returns [(word, start, end)] (empty if unknown)."""
    if offline:  # silent placeholder, ~2.7 words/sec
        secs = max(1.5, len(text.split()) / 2.7)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{secs:.2f}", str(path)])
        return []
    return asyncio.run(_tts(text, _VOICE, cfg.get("voice_rate", "+0%"), path))


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.strip())


# ---------------------------------------------------------------- footage (Pexels free API)
def fetch_clip(keyword, dest, used):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return False
    r = requests.get(
        "https://api.pexels.com/videos/search",
        headers={"Authorization": key},
        params={"query": keyword, "orientation": "portrait", "size": "medium", "per_page": 15},
        timeout=30,
    )
    if r.status_code != 200:
        return False
    vids = [v for v in r.json().get("videos", []) if v["id"] not in used]
    random.shuffle(vids)
    for v in vids:
        files = [f for f in v["video_files"] if f.get("height") and f["height"] >= 1280 and f.get("width", 0) <= 1440]
        if not files:
            continue
        f = sorted(files, key=lambda x: x["height"])[0]
        with requests.get(f["link"], stream=True, timeout=60) as resp:
            resp.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in resp.iter_content(1 << 20):
                    fh.write(chunk)
        used.add(v["id"])
        return True
    return False


def fetch_commons_video(keyword, dest, used):
    """Key-free real moving footage from Wikimedia Commons (free-licensed videos)."""
    hdr = {"User-Agent": "autoreels/1.0 (https://github.com/Ashishkumary0606/autoreels)"}
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                    "gsrsearch": f"filetype:video {keyword}", "gsrlimit": 20,
                    "prop": "videoinfo", "viprop": "url|size|mime|duration|derivatives"},
            headers=hdr, timeout=30)
        pages = list((r.json().get("query", {}).get("pages", {}) or {}).values())
    except Exception as e:
        print(f"  commons failed: {e}", file=sys.stderr)
        return False
    random.shuffle(pages)
    for p in pages:
        vi = (p.get("videoinfo") or [{}])[0]
        pid = "c" + str(p.get("pageid"))
        if pid in used or not vi.get("url"):
            continue
        if not (3 <= (vi.get("duration") or 0) <= 120) or (vi.get("size") or 0) > 60_000_000:
            continue
        url = vi["url"]
        for d in vi.get("derivatives") or []:  # prefer a small mp4/webm transcode
            if d.get("src") and d.get("type", "").startswith(("video/mp4", "video/webm")) and "480p" in d.get("transcodekey", "") + d.get("src", ""):
                url = d["src"]
                break
        try:
            resp = requests.get(url, headers=hdr, timeout=90)
            if resp.status_code != 200 or len(resp.content) < 50000:
                continue
            Path(dest).write_bytes(resp.content)
            run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(dest)])
            used.add(pid)
            return True
        except Exception as e:
            print(f"  commons download failed: {e}", file=sys.stderr)
            continue
    return False


def fetch_any_video(keyword, dest, used):
    """Try the scene keyword, then broader words, until a moving clip is found."""
    words = keyword.split()
    tries = [keyword] + ([words[-1]] if len(words) > 1 else []) + ["nature", "timelapse", "city", "ocean", "clouds", "space", "people", "water"]
    seen = []
    for q in tries:
        if q in seen:
            continue
        seen.append(q)
        if fetch_commons_video(q, dest, used):
            return True
    return False


def fetch_gemini_image(scene, kw, cfg, dest):
    """AI-generated picture for the scene using the Gemini image model (same free API key)."""
    import base64

    key = os.environ.get("GEMINI_API_KEY")
    if not key or not cfg.get("ai_images", False):  # off by default: the free key has no image quota
        return False
    model = cfg.get("image_model", "gemini-2.5-flash-image")
    prompt = (
        f"Create a vivid, cinematic, high-quality vertical 9:16 illustration for a short video scene about: "
        f"{scene['text']} (visual theme: {kw}). Rich colors, dramatic lighting, detailed, modern style. "
        "Absolutely no text, letters, numbers, logos or watermarks in the image."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    for attempt in range(2):
        try:
            r = requests.post(
                url, params={"key": key},
                json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseModalities": ["IMAGE", "TEXT"]}},
                timeout=120)
            if r.status_code == 200:
                for part in r.json()["candidates"][0]["content"]["parts"]:
                    blob = part.get("inlineData") or part.get("inline_data")
                    if blob and blob.get("data"):
                        Path(dest).write_bytes(base64.b64decode(blob["data"]))
                        run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(dest)])
                        return True
                print("  gemini image: no image in reply", file=sys.stderr)
                return False
            print(f"  gemini image attempt {attempt + 1}: HTTP {r.status_code} {r.text[:160]}", file=sys.stderr)
            if r.status_code == 429:
                time.sleep(25)
                continue
            return False
        except Exception as e:
            print(f"  gemini image failed: {e}", file=sys.stderr)
            return False
    return False


def fetch_ai_image(keyword, dest, used):
    """Key-free AI picture that matches the scene (Pollinations)."""
    import urllib.parse

    prompt = f"{keyword}, cinematic photo, dramatic lighting, vertical, ultra detailed, no text"
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt)
    for attempt in range(1):
        try:
            resp = requests.get(
                url,
                params={"width": 1080, "height": 1920, "nologo": "true", "seed": random.randint(1, 10**6), "model": "flux"},
                headers={"User-Agent": "autoreels/1.0"},
                timeout=45,
            )
            if resp.status_code == 200 and len(resp.content) > 20000:
                Path(dest).write_bytes(resp.content)
                run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(dest)])
                return True
            print(f"  pollinations attempt {attempt + 1}: HTTP {resp.status_code}, {len(resp.content)} bytes", file=sys.stderr)
        except Exception as e:
            print(f"  pollinations attempt {attempt + 1} failed: {e}", file=sys.stderr)
        time.sleep(4)
    return False


def fetch_image(keyword, dest, used):
    """Key-free CC0 / public-domain photo from Openverse."""
    for tall in (True, False):
        params = {"q": keyword, "license": "cc0,pdm", "category": "photograph", "size": "large", "page_size": 20}
        if tall:
            params["aspect_ratio"] = "tall"
        try:
            r = requests.get("https://api.openverse.org/v1/images/", params=params,
                             headers={"User-Agent": "autoreels/1.0"}, timeout=30)
            if r.status_code != 200:
                print(f"  openverse HTTP {r.status_code}", file=sys.stderr)
                continue
            items = [x for x in r.json().get("results", []) if x["id"] not in used and x.get("url")]
        except Exception as e:
            print(f"  openverse failed: {e}", file=sys.stderr)
            continue
        random.shuffle(items)
        for it in items[:6]:
            try:
                resp = requests.get(it["url"], headers={"User-Agent": "autoreels/1.0"}, timeout=30)
                if resp.status_code != 200 or len(resp.content) < 30000:
                    continue
                Path(dest).write_bytes(resp.content)
                run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(dest)])
                used.add(it["id"])
                return True
            except Exception:
                continue
    return False


# ---------------------------------------------------------------- captions
def _ts(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def make_ass(text, words, dur, path):
    """Word-by-word animated captions: 2-3 words on screen, the spoken word is gold and pops."""
    if not words:  # no timings: spread the words evenly
        toks = text.split()
        step = (dur - 0.3) / max(1, len(toks))
        words = [(w, i * step, (i + 1) * step) for i, w in enumerate(toks)]
    chunks, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        joined = " ".join(words[j][0] for j in cur)
        if len(cur) >= 3 or len(joined) >= 13 or w[0].rstrip()[-1:] in ".,!?;:":
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
        "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
        "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
        "Style: Default,DejaVu Sans,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,9,4,5,70,70,0,1\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    lines = []
    for ch in chunks:
        for k, idx in enumerate(ch):
            start = words[idx][1]
            nxt = words[idx + 1][1] if idx + 1 < len(words) else dur
            end = words[ch[k + 1]][1] if k + 1 < len(ch) else min(words[idx][2] + 0.12, nxt, dur)
            parts = []
            for j in ch:
                w = words[j][0].upper()
                if j == idx:
                    parts.append("{\\c&H" + _ACC + "&\\i1\\fscx70\\fscy70\\t(0,140,\\fscx122\\fscy122)}" + w + "{\\r}")
                else:
                    parts.append(w)
            lines.append(f"Dialogue: 0,{_ts(start)},{_ts(end)},Default,,0,0,0,,{{\\an5\\pos(540,1130)}}" + " ".join(parts))
    Path(path).write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- render
ICON_SET = list("\u26a1\u2602\u2708\u260e\u2696\u26a0\u2620\u231b\u265b\u2709\u2693\u2600\u2601\u2744\u2615\u2702\u270e\u2699\u2302\u265e\u2605\u2665\u2622\u2694\u2713\u2717$\u20ac\u20b9%")
ICON_COLORS = [(0, 215, 255), (40, 160, 255), (60, 60, 230), (80, 200, 90), (230, 200, 0), (200, 80, 170)]


def render_icon_bg(ch, dur, acc, out, font_path, seed=0):
    """Animated background: a glowing white icon that pops inside a ring that draws itself, drifting dots."""
    import math
    import numpy as np
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    W, H, FPS = 1080, 1920, 30
    size = 520
    f = ImageFont.truetype(font_path, size)
    l, tp, r, b = f.getbbox(ch)
    im = Image.new("L", (size * 2, size * 2), 0)
    ImageDraw.Draw(im).text((size - (l + r) / 2, size - (tp + b) / 2), ch, font=f, fill=255)
    sp = np.array(im)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W * .75)) ** 2 + ((yy - 820) / (H * .55)) ** 2)
    base = np.clip(1 - d, 0, 1) ** 1.6
    rng = np.random.RandomState(seed)
    dots = rng.rand(26, 3)
    accv = np.array(acc, np.float32)
    n = int(dur * FPS)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        t = i / FPS
        frame = ((base * (0.22 + 0.04 * math.sin(t * 1.5)))[..., None] * accv[None, None, :] * 0.9 + 6).astype(np.float32)
        for x, y, s in dots:
            cv2.circle(frame, (int(x * W), int((y * H - t * (20 + 60 * s) * 3) % H)), 3 + int(4 * s), (accv * 0.55).tolist(), -1, cv2.LINE_AA)
        ring = np.zeros((H, W), np.float32)
        cv2.ellipse(ring, (W // 2, 820), (360, 360), -90, 0, 360 * min(1, t / 0.6), 1.0, 10, cv2.LINE_AA)
        frame += ring[..., None] * accv[None, None, :] * 0.9
        u = min(1, t / 0.45)
        k = (1 + 2.70158 * (u - 1) ** 3 + 1.70158 * (u - 1) ** 2) * (1 + 0.025 * math.sin(t * 2.2))
        s = max(0.01, k * 1.15)
        M = np.float32([[s, 0, W / 2 - sp.shape[1] * s / 2], [0, s, 820 - sp.shape[0] * s / 2 - 8 * math.sin(t * 2)]])
        a = cv2.warpAffine(sp, M, (W, H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC).astype(np.float32) / 255
        frame += cv2.GaussianBlur(a, (0, 0), 28)[..., None] * accv[None, None, :] * 0.96
        frame = frame * (1 - a[..., None]) + 245 * a[..., None]
        if t > dur - 0.2:
            frame *= max(0, (dur - t) / 0.2)
        p.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    p.wait()


def render_card_bg(kind, scene, dur, acc, out, font_path, seed=0):
    """Own-drawn animated scenes: stat (counting number), chart (rising bars), words (slamming key words)."""
    import math, re
    import numpy as np
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    W, H, FPS = 1080, 1920, 30
    CY = 700
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W * .75)) ** 2 + ((yy - CY) / (H * .55)) ** 2)
    base = np.clip(1 - d, 0, 1) ** 1.6
    rng = np.random.RandomState(seed)
    dots = rng.rand(26, 3)
    accv = np.array(acc, np.float32)
    big = str(scene.get("big") or "").strip()[:14] or str(scene.get("text", "")).split(".")[0][:14]
    small = str(scene.get("small") or "").strip()[:36]
    vals = [float(v) for v in (scene.get("values") or []) if isinstance(v, (int, float))][:6]
    if kind == "chart" and len(vals) < 3:
        kind = "words" if big else "stat"

    def sprite(text, maxw, start, color=255):
        size = start
        while size > 30:
            f = ImageFont.truetype(font_path, size)
            l, tp, r, b = f.getbbox(text)
            if r - l <= maxw:
                break
            size -= 6
        im = Image.new("L", (r - l + 80, b - tp + 80), 0)
        ImageDraw.Draw(im).text((40 - l, 40 - tp), text, font=f, fill=color)
        return np.array(im)

    def put(frame, sp, cx, cy, s, alpha, glow=True, col=None):
        if s <= 0.01 or alpha <= 0:
            return
        M = np.float32([[s, 0, cx - sp.shape[1] * s / 2], [0, s, cy - sp.shape[0] * s / 2]])
        a = cv2.warpAffine(sp, M, (W, H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC).astype(np.float32) / 255 * alpha
        if glow:
            frame += cv2.GaussianBlur(a, (0, 0), 22)[..., None] * accv[None, None, :] * 0.9
        c = np.array(col if col is not None else (245, 245, 245), np.float32)
        frame[:] = frame * (1 - a[..., None]) + c[None, None, :] * a[..., None]

    m = re.match(r"^([^\d]*)([\d][\d,.]*)(.*)$", big)
    num = None
    if kind == "stat" and m:
        try:
            num = (m.group(1), float(m.group(2).replace(",", "")), m.group(3), "." in m.group(2))
        except ValueError:
            num = None
    small_sp = sprite(small, 900, 54) if small else None
    words_sp = sprite(big.upper(), 940, 230) if kind == "words" else None
    n = int(dur * FPS)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    last_text = None
    stat_sp = None
    for i in range(n):
        t = i / FPS
        frame = ((base * (0.22 + 0.04 * math.sin(t * 1.5)))[..., None] * accv[None, None, :] * 0.9 + 6).astype(np.float32)
        for x, y, s in dots:
            cv2.circle(frame, (int(x * W), int((y * H - t * (20 + 60 * s) * 3) % H)), 3 + int(4 * s), (accv * 0.55).tolist(), -1, cv2.LINE_AA)
        u = min(1, t / 0.45)
        back = 1 + 2.70158 * (u - 1) ** 3 + 1.70158 * (u - 1) ** 2
        if kind == "stat":
            if num:
                e = 1 - (1 - min(1, t / 1.0)) ** 3
                v = num[1] * e
                txt = num[0] + (f"{v:,.1f}" if num[3] else f"{v:,.0f}") + num[2]
            else:
                txt = big
            if txt != last_text:
                stat_sp = sprite(txt, 940, 260)
                last_text = txt
            put(frame, stat_sp, W // 2, CY - 30, max(0.01, back) * 1.0, 1.0)
            bar = int(420 * min(1, max(0, (t - 0.3) / 0.5)))
            if bar > 0:
                cv2.rectangle(frame, (W // 2 - bar // 2, CY + 150), (W // 2 + bar // 2, CY + 162), accv.tolist(), -1, cv2.LINE_AA)
            if small_sp is not None:
                put(frame, small_sp, W // 2, CY + 260, 1.0, min(1, max(0, (t - 0.5) / 0.4)), glow=False)
        elif kind == "words":
            u2 = min(1, t / 0.3)
            put(frame, words_sp, W // 2, CY, 1.6 - 0.6 * (1 - (1 - u2) ** 3), min(1, t / 0.15))
            bar = int(520 * min(1, max(0, (t - 0.25) / 0.5)))
            if bar > 0:
                cv2.rectangle(frame, (W // 2 - bar // 2, CY + words_sp.shape[0] // 2 + 20), (W // 2 + bar // 2, CY + words_sp.shape[0] // 2 + 34), accv.tolist(), -1, cv2.LINE_AA)
            if small_sp is not None:
                put(frame, small_sp, W // 2, CY + words_sp.shape[0] // 2 + 120, 1.0, min(1, max(0, (t - 0.5) / 0.4)), glow=False)
        elif kind == "chart":
            lo, hi = min(0, min(vals)), max(vals)
            span = (hi - lo) or 1
            k = len(vals)
            bw, gap = 110, 36
            x0 = W // 2 - (k * bw + (k - 1) * gap) // 2
            ybase, hmax = CY + 330, 640
            cv2.line(frame, (x0 - 30, ybase), (x0 + k * bw + (k - 1) * gap + 30, ybase), (200, 200, 200), 4, cv2.LINE_AA)
            for j, v in enumerate(vals):
                g = min(1, max(0, (t - 0.1 - 0.12 * j) / 0.6))
                g = 1 - (1 - g) ** 3
                hh = int((v - lo) / span * hmax * g) + 6
                xa = x0 + j * (bw + gap)
                colr = accv.tolist() if j == k - 1 else (235, 235, 235)
                cv2.rectangle(frame, (xa, ybase - hh), (xa + bw, ybase), colr, -1, cv2.LINE_AA)
            if small_sp is not None:
                put(frame, small_sp, W // 2, ybase + 110, 1.0, min(1, max(0, (t - 0.6) / 0.4)), glow=False)
        if t > dur - 0.2:
            frame *= max(0, (dur - t) / 0.2)
        p.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    p.wait()


def render_scene(idx, scene, cfg, offline, used):
    audio = TMP / f"a{idx}.mp3"
    words = make_voice(scene["text"], cfg, audio, offline)
    dur = duration(audio) + 0.3

    clip = TMP / f"c{idx}.mp4"
    kw0 = scene.get("keyword", "nature")
    img = TMP / f"i{idx}.img"
    _vis = scene.get("visual", "icon")
    _own = cfg.get("style") == "own"
    if _own and _vis not in ("stat", "chart", "words", "icon"):
        _vis = "icon"
    use_icon = (cfg.get("style") == "icons" and scene.get("icon") in ICON_SET and _vis != "photo") or (_own and not offline)
    if use_icon:
        try:
            _col = ICON_COLORS[(idx + _ICON_OFFSET) % len(ICON_COLORS)]
            if _own and _vis in ("stat", "chart", "words"):
                render_card_bg(_vis, scene, dur, _col, clip, cfg["font"], seed=idx)
            elif scene.get("icon") in ICON_SET:
                render_icon_bg(scene["icon"], dur, _col, clip, cfg["font"], seed=idx)
            else:
                render_card_bg("words", scene, dur, _col, clip, cfg["font"], seed=idx)
        except Exception as e:
            print("icon scene failed, using footage:", e, file=sys.stderr)
            use_icon = False
    ai_img = (not use_icon) and (not offline) and fetch_gemini_image(scene, kw0, cfg, img)
    have_clip = use_icon or ((not ai_img) and (not offline) and (fetch_clip(kw0, clip, used) or fetch_any_video(kw0, clip, used)))
    img = TMP / f"i{idx}.img"
    kw = scene.get("keyword", "nature")
    have_img = ai_img or ((not have_clip) and (not offline) and fetch_image(kw, img, used))
    print(f"scene {idx}: voice {dur:.1f}s, words timed {len(words)}, background = {'ICON ' + str(scene.get('icon')) if use_icon else 'video clip' if have_clip else 'photo' if have_img else 'GRADIENT (no picture found)'}", file=sys.stderr)
    if have_clip:
        src = ["-stream_loop", "-1", "-i", str(clip)]
    elif have_img:
        src = ["-loop", "1", "-framerate", "30", "-i", str(img)]
    else:  # fallback: animated gradient background
        colors = random.choice([("0x1d2671", "0xc33764"), ("0x0f2027", "0x2c5364"), ("0x41295a", "0x2f0743")])
        src = ["-f", "lavfi", "-i", f"gradients=s=1080x1920:c0={colors[0]}:c1={colors[1]}:speed=0.02:d={dur:.2f}"]

    ass = TMP / f"t{idx}.ass"
    make_ass(scene["text"], words, dur, ass)
    if idx == 0 and _STATE["title"] and not offline:
        tl = "\\N".join(textwrap.wrap(_STATE["title"].upper().replace("{", "").replace("}", ""), 18))
        with open(ass, "a", encoding="utf-8") as fh:
            fh.write("Dialogue: 6,0:00:00.00,0:00:02.40,Default,,0,0,0,,"
                     "{\\an8\\pos(540,300)\\fs78\\1c&H" + _ACC + "&\\3c&H00000000&\\bord10\\shad4\\fad(150,300)}" + tl + "\n")
    frames = int(dur * 30) + 2
    if have_img:
        # upscale first so the slow zoom/pan is smooth, then alternate zoom-in, zoom-out and drift
        motion = [
            "z='min(1+0.0009*on,1.3)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
            "z='max(1.3-0.0009*on,1.0)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
            f"z='1.25':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)'",
        ][idx % 3]
        base = (
            "scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,"
            f"zoompan={motion}:d=1:s=1080x1920:fps=30,"
        )
    else:
        base = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,"
    vf = (
        base
        + ("" if use_icon else "eq=brightness=-0.12:contrast=1.08:saturation=1.2,vignette=PI/4.5,")
        + f"ass={ass}:fontsdir=/usr/share/fonts/truetype/dejavu,"
        + f"fade=t=in:st=0:d=0.2,fade=t=out:st={max(0.0, dur - 0.2):.2f}:d=0.2"
    )
    out = TMP / f"s{idx}.mp4"
    run([
        "ffmpeg", "-y", *src, "-i", str(audio),
        "-vf", vf, "-af", "apad,aresample=44100", "-ac", "2",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(out),
    ])
    return out


import random as _rnd
_ACC = _rnd.choice(["0000D7FF","000080FF","00E0E000","0050E050"])
_ACC6 = _ACC[2:]
_VOICE = _rnd.choice(["en-US-AndrewNeural","en-US-BrianNeural","en-US-GuyNeural","en-US-ChristopherNeural"])
print("voice:", _VOICE, "accent:", _ACC)
_ICON_OFFSET = _rnd.randrange(6)
_STATE = {"title": ""}


def finish_video(src, dst):
    """Final pass: moving progress bar + soft background music; also normalises the file for Instagram."""
    import shutil

    try:
        total = duration(src)
        ms = int(total * 1000)
        ass = TMP / "bar.ass"
        head = (
            "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
            "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: Default,DejaVu Sans,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,0,5,10,10,10,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
        )
        bar = ("Dialogue: 5,0:00:00.00,0:00:" + f"{total:05.2f}" + ",Default,,0,0,0,,"
               "{\\an7\\pos(0,1890)\\p1\\bord0\\shad0\\1c&H" + _ACC6 + "&\\fscx0\\t(0," + str(ms) + ",\\fscx100)}"
               "m 0 0 l 1080 0 l 1080 14 l 0 14\n")
        ass.write_text(head + bar, encoding="utf-8")
        fc = (
            "[1:a][2:a][3:a][4:a]amix=inputs=4:normalize=0,volume=0.06,lowpass=f=1200,tremolo=f=0.25:d=0.5,afade=t=in:d=1.5[m];"
            "[0:a][m]amix=inputs=2:duration=first:normalize=0[a];"
            f"[0:v]ass={ass}:fontsdir=/usr/share/fonts/truetype/dejavu[v]"
        )
        run(["ffmpeg", "-y", "-i", str(src),
             "-f", "lavfi", "-i", "sine=f=130.81", "-f", "lavfi", "-i", "sine=f=164.81",
             "-f", "lavfi", "-i", "sine=f=196", "-f", "lavfi", "-i", "sine=f=261.63",
             "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-r", "30",
             "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(dst)])
    except Exception as e:
        print(f"  finish pass failed, using plain video: {e}", file=sys.stderr)
        shutil.copy(src, dst)


def cmd_make(offline):
    cfg = load_cfg()
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    for f in TMP.glob("*"):
        f.unlink()
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []

    data = SAMPLE if offline else gen_script(cfg, history)
    print("Title:", data["title"])
    _STATE["title"] = data["title"]

    used, parts = set(), []
    for i, sc in enumerate(data["scenes"]):
        parts.append(render_scene(i, sc, cfg, offline, used))

    lst = TMP / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    name = f"video_{os.environ.get('GITHUB_RUN_ID') or datetime.now().strftime('%Y%m%d%H%M%S')}.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(TMP / "joined.mp4")])
    finish_video(TMP / "joined.mp4", OUT / name)

    tags = " ".join("#" + t.strip("# ").replace(" ", "") for t in data.get("hashtags", []))
    meta = {
        "file": name,
        "title": data["title"][:95],
        "description": f"{data.get('description', '')}\n\n{tags} #Shorts",
        "tags": [t.strip("# ") for t in data.get("hashtags", [])],
        "caption": f"{data['title']}\n\n{data.get('description', '')}\n\n{tags}"[:2150],
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if not offline:
        HISTORY.write_text(json.dumps(history + [data["title"]], ensure_ascii=False, indent=1), encoding="utf-8")
    print("Built", OUT / name, f"({duration(OUT / name):.1f}s)")


# ---------------------------------------------------------------- publish
def upload_youtube(meta):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": meta["title"] + " #Shorts" if len(meta["title"]) < 90 else meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "categoryId": "27",
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(OUT / meta["file"]), resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    print("YouTube OK: https://youtube.com/shorts/" + resp["id"])


def upload_instagram(meta):
    base = "https://graph.facebook.com/v21.0"
    uid, token = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    uid = requests.get(f"{base}/me/accounts", params={"fields": "instagram_business_account", "access_token": token}, timeout=30).json()["data"][0]["instagram_business_account"]["id"]
    video_url = "resumable-upload"
    r = requests.post(
        f"{base}/{uid}/media",
        data={"media_type": "REELS", "upload_type": "resumable", "caption": meta["caption"], "share_to_feed": "true", "access_token": token},
        timeout=60,
    )
    not r.ok and print("IG ERROR", r.text, file=sys.stderr); r.raise_for_status()
    cid = r.json()["id"]
    blob = (OUT / meta["file"]).read_bytes()
    try:
        subprocess.run(["bash", "-c", "which ffprobe >/dev/null || (sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg) >/dev/null 2>&1; ffprobe -v error -show_entries stream=codec_name,profile,level,width,height,r_frame_rate,avg_frame_rate,pix_fmt,sample_rate,channels,duration,bit_rate,nb_frames -show_entries format=size,duration,format_name -of compact " + str(OUT / meta["file"])], check=False, timeout=240)
    except Exception as ex:
        print("probe failed", ex)
    up = requests.post(
        f"https://rupload.facebook.com/ig-api-upload/v21.0/{cid}",
        headers={"Authorization": "OAuth " + token, "offset": "0", "file_size": str(len(blob))},
        data=blob, timeout=600,
    )
    print("IG file upload:", up.status_code, up.text[:200])
    up.raise_for_status()
    for _ in range(40):
        s = requests.get(f"{base}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30).json()
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram processing failed: {s} | url={video_url} | caption_len={len(meta['caption'])}")
        time.sleep(8)
    else:
        raise RuntimeError("Instagram processing timed out")
    p = requests.post(f"{base}/{uid}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60)
    p.raise_for_status()
    print("Instagram OK:", p.json())


def cmd_publish():
    meta = json.loads((OUT / "meta.json").read_text(encoding="utf-8"))
    cfg = load_cfg()
    failed = []
    for name, fn, enabled in (
        ("youtube", upload_youtube, cfg.get("post_youtube", True)),
        ("instagram", upload_instagram, cfg.get("post_instagram", True)),
    ):
        if not enabled:
            continue
        try:
            fn(meta)
        except Exception as e:  # keep going so one platform failing doesn't block the other
            print(f"{name} FAILED: {e}", file=sys.stderr)
            failed.append(name)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["make", "publish"])
    ap.add_argument("--offline", action="store_true", help="no APIs: sample script, silent audio, gradient background")
    a = ap.parse_args()
    cmd_make(a.offline) if a.command == "make" else cmd_publish()
