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


TUT_STEPS = ["SETUP", "TOOLS", "SCRIPT", "POST"]


def gen_script(cfg, history):
    if cfg.get("mode") == "tutorial":
        return gen_tutorial(cfg, history)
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
 - "visual" is the picture we DRAW for the scene, one of: "stat" (a big animated number or short fact: fill "big" max 9 characters such as "$440M", "45 min", "1 in 3", "2001" and "small" max 32 characters explaining it), "chart" (bars that rise or fall: fill "values" with 4 to 6 numbers that really show the trend, and "small" as the label), "words" (one or two huge key words: fill "big" max 14 characters, e.g. "THE TYPO", "BANKRUPT"), or "icon" (a glowing symbol for an abstract idea). Use a stat or chart whenever the scene contains a real number. Never use the same visual twice in a row. Scene 1 is "words" or "stat". The LAST scene must be visual "cta": fill "big" with ONE single easy word the viewer should comment to get more (for example STORY), and "small" empty; its spoken text tells viewers to follow and comment that word. Every non-cta scene also gets "tag": a 1-3 word label above the picture in capitals such as "THE MISTAKE", "THE NUMBERS", "THE TWIST", "THE LESSON".
 - "icon" is ONE symbol copied exactly from this list that best matches the scene: \u26a1 shock/speed/energy, \u2602 insurance/protection, \u2708 travel/airline, \u260e phone call, \u2696 law/court/judge, \u26a0 warning/scam/risk, \u2620 collapse/danger/death, \u231b time/deadline, \u265b power/king/empire, \u2709 letter/message, \u2693 ships/trade, \u2600 growth/hope, \u2601 uncertainty, \u2744 freeze/cold, \u2615 daily life, \u2702 cut/loss, \u270e contract/signature, \u2699 factory/process, \u2302 bank/house/building, \u265e strategy/plan, \u2605 success/fame, \u2665 trust/love, \u2622 crisis, \u2694 rivalry/war, \u2713 solved/true, \u2717 failed/false, $ \u20ac \u20b9 money, % interest/percent. Use a different icon in each scene when possible.
 - "keyword" is a 1-3 word ENGLISH search term for stock footage of the literal THING shown in that scene: a concrete filmable noun (e.g. "stock market trading floor", "bank building", "cash money", "courtroom", "factory assembly line", "city skyline night", "airport", "diamond jewelry"). Never abstract words like "success", "twist" or "lesson"; never repeat the same keyword in two scenes.
- title per the rules above. description max 300 chars. hashtags: 5-8 words without the # sign.
Return JSON: {{"title": str, "description": str, "hashtags": [str], "scenes": [{{"text": str, "keyword": str, "icon": str, "visual": "stat" or "chart" or "words" or "icon", "big": str, "small": str, "values": [number], "tag": str}}]}}"""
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
    tag = str(scene.get("tag") or "").strip().upper()[:24]
    tag_sp = sprite(tag, 560, 40) if tag else None
    word = str(scene.get("big") or "STORY").strip().upper()[:14] or "STORY"
    if kind == "cta":
        cta_title = sprite('Comment "' + word + '"', 940, 120)
        cta_name = sprite("Follow for the full story", 700, 46)
        cta_ph = sprite("Add a comment...", 500, 40, 120)
        cta_btn = sprite("Follow", 300, 52)
        cta_post = sprite("Post", 200, 40)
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
        if tag_sp is not None:
            ta = min(1, max(0, (t - 0.1) / 0.3))
            tw, th = tag_sp.shape[1] + 20, tag_sp.shape[0] + 10
            if ta > 0:
                ov = frame.copy()
                cv2.rectangle(ov, (W // 2 - tw // 2, 330 - th // 2), (W // 2 + tw // 2, 330 + th // 2), accv.tolist(), 5, cv2.LINE_AA)
                frame[:] = frame * (1 - ta) + ov * ta
                put(frame, tag_sp, W // 2, 330, 1.0, ta, glow=False, col=accv.tolist())
        if kind == "cta":
            g = 1 - (1 - min(1, t / 0.5)) ** 3
            put(frame, cta_title, W // 2, 520, 1.0, min(1, t / 0.25))
            cy0 = int(700 + (1 - g) * 80)
            x1, x2, y1, y2 = 140, 940, cy0, cy0 + 620
            ov = frame.copy()
            cv2.rectangle(ov, (x1, y1), (x2, y2), (250, 250, 250), -1, cv2.LINE_AA)
            frame[:] = frame * (1 - g) + ov * g
            if g > 0.6:
                cv2.circle(frame, (x1 + 90, y1 + 90), 50, accv.tolist(), -1, cv2.LINE_AA)
                put(frame, cta_name, x1 + 430, y1 + 90, 1.0, 1.0, glow=False, col=(40, 40, 40))
                bt = min(1, max(0, (t - 0.5) / 0.3))
                bx = (x1 + 40, y1 + 190, x2 - 40, y1 + 290)
                cv2.rectangle(frame, bx[:2], bx[2:], (230, 120, 20), -1, cv2.LINE_AA)
                put(frame, cta_btn, W // 2, y1 + 240, 1.0, 1.0, glow=False, col=(255, 255, 255))
                cv2.rectangle(frame, (x1 + 40, y1 + 340), (x2 - 40, y1 + 560), (225, 225, 225), 3, cv2.LINE_AA)
                typed = min(1, max(0, (t - 1.0) / 1.0))
                put(frame, cta_ph, x1 + 330, y1 + 390, 1.0, 1.0 - typed * 0.0, glow=False, col=(140, 140, 140))
                cv2.rectangle(frame, (x2 - 220, y1 + 480), (x2 - 60, y1 + 540), (230, 120, 20), -1, cv2.LINE_AA)
                put(frame, cta_post, x2 - 140, y1 + 510, 0.9, 1.0, glow=False, col=(255, 255, 255))
                # cursor moving to the Post button
                cp = min(1, max(0, (t - 0.8) / 1.0))
                cx = int((W // 2 + 120) + ((x2 - 150) - (W // 2 + 120)) * cp)
                cyy = int((y1 + 280) + ((y1 + 520) - (y1 + 280)) * cp)
                cv2.fillPoly(frame, [np.array([[cx, cyy], [cx, cyy + 56], [cx + 16, cyy + 42], [cx + 40, cyy + 40]], np.int32)], (20, 20, 20), cv2.LINE_AA)
        elif kind == "stat":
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


# ---------------------------------------------------------------- tutorial mode
def gen_tutorial(cfg, history):
    key = os.environ["GEMINI_API_KEY"]
    model = cfg.get("gemini_model", "gemini-2.5-flash")
    topic = cfg.get("tutorial_topic", "")
    longv = bool(cfg.get("tutorial_long"))
    prompt = f"""You write scripts for a vertical how-to tutorial video ({"2 to 2.5 minutes" if longv else "40-52 seconds"}) in the style of AI-tool tutorial creators: calm, clear, step by step.
Topic: {topic}
Language: simple, clear English for Indian viewers. Short sentences, no hype words.
Do NOT repeat these earlier titles: {json.dumps(history[-30:])}

Rules:
- EXACTLY {"38 to 42" if longv else "13 to 15"} scenes, each spoken in about 3 seconds. Each "text" is ONE short phrase of 6 to 9 words. Together they read as one continuous spoken script.
- Structure: scene 1 kind "intro" (a hook: the problem, then the promise). Then the setup in 4 steps (top-level "steps" = 4 one-word step names in capitals, for example SETUP, TOOLS, SCRIPT, POST). Give each step {"8 to 10" if longv else "2 to 3"} scenes of kind "step" with "step" set to 1, 2, 3 or 4 in order. The LAST scene is kind "cta": its "big" is ONE easy word to comment (for example AUTO) and the spoken text tells viewers to follow and comment that word to get the free setup.
- Use ONLY facts from the topic text. Do not invent tools, prices or features.
- For kind "step" scenes fill: "pre" (like "STEP 1 \u00b7 SETUP"), "title" (1-2 plain words in white), "hl" (1-2 words that are shown highlighted in a box), "url" (a real short address or command shown in a window bar, taken from the topic, e.g. github.com), "lines" (1 to 3 short items of 1-4 words each, shown as a checklist inside the window).
- For the intro scene fill "title" and "hl" only (big words). For cta fill "big".
- title (max 60 chars, curiosity-driven, not all caps), description (max 300 chars), hashtags (5-8 words without #).
Return JSON: {{"title": str, "description": str, "hashtags": [str], "steps": [str], "scenes": [{{"text": str, "kind": "intro" or "step" or "cta", "step": int, "pre": str, "title": str, "hl": str, "url": str, "lines": [str], "big": str}}]}}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    r = requests.post(url, params={"key": key}, json={"contents": [{"parts": [{"text": prompt}]}],
                      "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8}}, timeout=90)
    r.raise_for_status()
    data = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
    assert data["scenes"], "no scenes returned"
    st = [str(s).upper()[:9] for s in data.get("steps", [])][:4]
    while len(st) < 4:
        st.append(TUT_STEPS[len(st)])
    TUT_STEPS[:] = st
    return data


def render_tut_bg(scene, dur, out, font_path, seed, steps):
    """Tutorial look: dark warm background, 4-step progress bar, big title with a boxed key word, app-window mock-up."""
    import math
    import numpy as np
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    W, H, FPS = 1080, 1920, 30
    ACC, GOLD, WHITE, DIM = (214, 76, 70), (231, 176, 98), (245, 240, 236), (120, 105, 100)
    kind = scene.get("kind", "step")
    step = int(scene.get("step") or 0) if str(scene.get("step") or "0").isdigit() else 0
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((xx - W / 2) / (W * .8)) ** 2 + ((yy - 760) / (H * .5)) ** 2)
    glow = np.clip(1 - d, 0, 1) ** 1.8
    base = np.zeros((H, W, 3), np.float32)
    for c, (lo, hi) in enumerate(zip((16, 11, 12), (92, 40, 30))):
        base[..., c] = lo + (hi - lo) * glow
    def font(sz):
        return ImageFont.truetype(font_path, sz)
    def fit(text, maxw, start):
        sz = start
        while sz > 28 and font(sz).getlength(text) > maxw:
            sz -= 4
        return font(sz)
    def ease(x):
        x = min(1, max(0, x))
        return 1 - (1 - x) ** 3
    title = str(scene.get("title") or "").strip()[:22]
    hl = str(scene.get("hl") or "").strip()[:16]
    pre = str(scene.get("pre") or "").strip().upper()[:28]
    url = str(scene.get("url") or "").strip()[:34]
    lines = [str(x).strip()[:26] for x in (scene.get("lines") or []) if str(x).strip()][:3]
    big = str(scene.get("big") or "AUTO").strip().upper()[:12]
    n = int(dur * FPS)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        t = i / FPS
        pulse = 1 + 0.05 * math.sin(t * 1.6)
        fr = np.clip(base * pulse, 0, 255).astype(np.uint8)
        img = Image.fromarray(fr).convert("RGBA")
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dr = ImageDraw.Draw(lay)
        a_in = ease(t / 0.3)
        al = int(255 * a_in)
        up = int((1 - a_in) * 40)
        def col(c, a=al):
            return (c[0], c[1], c[2], a)
        # progress bar (always shown except intro)
        if kind != "intro":
            seg_w, gap, x0, y0 = 220, 16, 76, 150
            for j in range(4):
                xa = x0 + j * (seg_w + gap)
                dr.rounded_rectangle((xa, y0, xa + seg_w, y0 + 8), 4, fill=(70, 58, 56, 255))
                if kind == "cta" or j + 1 < step:
                    frac = 1.0
                elif j + 1 == step:
                    frac = ease(t / 0.7)
                else:
                    frac = 0
                if frac > 0:
                    dr.rounded_rectangle((xa, y0, xa + int(seg_w * frac), y0 + 8), 4, fill=ACC + (255,))
                lab = f"0{j + 1} {steps[j]}"
                lf = font(30)
                dr.text((xa, y0 + 24), lab, font=lf, fill=col(WHITE if (j + 1 == step or kind == "cta") else DIM, 255))
        if kind == "intro":
            f1 = fit(title.upper(), 900, 150)
            f2 = fit(hl.upper(), 800, 150)
            w1 = f1.getlength(title.upper()); w2 = f2.getlength(hl.upper())
            y1 = 640 + up
            dr.text(((W - w1) / 2, y1), title.upper(), font=f1, fill=col(WHITE))
            bw = w2 + 90
            bx = (W - bw) / 2
            sc = ease((t - 0.15) / 0.35)
            if sc > 0:
                cy = y1 + 270
                hh = 90 * sc
                dr.rounded_rectangle((bx, cy - hh, bx + bw, cy + hh), 30, fill=col(ACC, int(255 * sc)))
                dr.text(((W - w2) / 2, cy - 80), hl.upper(), font=f2, fill=col(WHITE, int(255 * sc)))
        elif kind == "cta":
            tf = font(110)
            s1 = 'Comment'
            dr.text(((W - tf.getlength(s1)) / 2, 400 + up), s1, font=tf, fill=col(WHITE))
            f2 = fit(big, 800, 150)
            w2 = f2.getlength(big); bw = w2 + 100; bx = (W - bw) / 2
            dr.rounded_rectangle((bx, 560 + up, bx + bw, 780 + up), 36, fill=col(ACC))
            dr.text(((W - w2) / 2, 575 + up), big, font=f2, fill=col(WHITE))
            # comment box mock-up with typing + cursor
            g = ease((t - 0.3) / 0.4)
            ga = int(255 * g)
            dr.rounded_rectangle((110, 860, 970, 1090), 28, fill=(250, 246, 242, ga))
            dr.ellipse((150, 890, 220, 960), fill=ACC + (ga,))
            dr.text((245, 905), "you", font=font(38), fill=(60, 50, 48, ga))
            typed = big[:max(0, min(len(big), int((t - 0.8) / 0.18)))]
            dr.text((150, 985), typed if typed else "Add a comment...", font=font(44), fill=(60, 50, 48, ga) if typed else (150, 140, 135, ga))
            dr.rounded_rectangle((790, 1020, 930, 1070), 18, fill=ACC + (ga,))
            dr.text((822, 1028), "Post", font=font(34), fill=(255, 255, 255, ga))
        else:
            if pre:
                pf = fit(pre, 900, 40)
                dr.text(((W - pf.getlength(pre)) / 2, 270 + up), pre, font=pf, fill=col(GOLD))
            if title:
                f1 = fit(title.upper(), 940, 120)
                dr.text(((W - f1.getlength(title.upper())) / 2, 335 + up), title.upper(), font=f1, fill=col(WHITE))
            if hl:
                f2 = fit(hl.upper(), 800, 120)
                w2 = f2.getlength(hl.upper()); bw = w2 + 80; bx = (W - bw) / 2
                sc = ease((t - 0.12) / 0.3)
                if sc > 0:
                    dr.rounded_rectangle((bx, 490 - 10 * sc, bx + bw, 490 + 140 * sc), 28, fill=col(ACC, int(255 * sc)))
                    dr.text(((W - w2) / 2, 498), hl.upper(), font=f2, fill=col(WHITE, int(255 * sc)))
            # window mock-up
            wa = ease((t - 0.2) / 0.4)
            if wa > 0:
                aw = int(255 * wa); wy = 690 + int((1 - wa) * 60)
                dr.rounded_rectangle((90, wy, 990, wy + 330), 30, fill=(40, 30, 32, aw), outline=(86, 66, 64, aw), width=3)
                for k, c in enumerate(((235, 90, 80), (240, 190, 60), (70, 190, 90))):
                    dr.ellipse((125 + k * 44, wy + 26, 149 + k * 44, wy + 50), fill=c + (aw,))
                if url:
                    dr.rounded_rectangle((260, wy + 14, 950, wy + 62), 22, fill=(22, 16, 17, aw))
                    uf = fit(url, 640, 30)
                    dr.text((284, wy + 22), url, font=uf, fill=(215, 205, 200, aw))
                for j, ln in enumerate(lines):
                    ra = ease((t - 0.55 - 0.4 * j) / 0.3)
                    if ra <= 0:
                        continue
                    ry = wy + 105 + j * 72
                    r_ = int(255 * ra)
                    dr.rounded_rectangle((125, ry, 955, ry + 60), 16, fill=(58, 44, 44, r_))
                    dr.ellipse((140, ry + 12, 176, ry + 48), fill=(70, 190, 90, r_))
                    dr.line((148, ry + 31, 156, ry + 39, 170, ry + 21), fill=(255, 255, 255, r_), width=4)
                    lf = fit(ln, 700, 36)
                    dr.text((200, ry + 8), ln, font=lf, fill=(240, 232, 228, r_))
        img = Image.alpha_composite(img, lay).convert("RGB")
        arr = np.array(img)[..., ::-1].astype(np.float32)
        if t > dur - 0.2:
            arr *= max(0, (dur - t) / 0.2)
        p.stdin.write(np.clip(arr, 0, 255).astype(np.uint8).tobytes())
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
    if cfg.get("mode") == "tutorial" and not offline:
        try:
            render_tut_bg(scene, dur, clip, cfg["font"], idx, TUT_STEPS)
            _TUT_OK = True
        except Exception as e:
            print("tutorial scene failed:", e, file=sys.stderr)
            _TUT_OK = False
    else:
        _TUT_OK = False
    _own = cfg.get("style") == "own"
    if _own and _vis not in ("stat", "chart", "words", "icon", "cta"):
        _vis = "icon"
    if _TUT_OK:
        _own = False
    use_icon = _TUT_OK or (cfg.get("style") == "icons" and scene.get("icon") in ICON_SET and _vis != "photo") or (_own and not offline)
    if use_icon and not _TUT_OK:
        try:
            _col = ICON_COLORS[(idx + _ICON_OFFSET) % len(ICON_COLORS)]
            if _own and _vis in ("stat", "chart", "words", "cta"):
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
    if idx == 0 and _STATE["title"] and not offline and cfg.get("mode") != "tutorial":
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
_c0 = load_cfg()
if _c0.get("mode") == "tutorial":
    _VOICE = _c0.get("voice", "en-IN-PrabhatNeural")
    _ACC = "004C4CD6"
    _ACC6 = _ACC[2:]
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
