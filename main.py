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
        {"text": "Honey never spoils. Not in a thousand years.", "keyword": "honey"},
        {"text": "Archaeologists found edible honey in ancient Egyptian tombs.", "keyword": "ancient egypt"},
        {"text": "Its low water content and acidity stop bacteria from growing.", "keyword": "science laboratory"},
        {"text": "Bees also add an enzyme that creates a natural preservative.", "keyword": "bees"},
        {"text": "Follow for more facts that sound fake but are true.", "keyword": "nature"},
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
- 6 to 9 scenes. Each scene "text" is one spoken sentence, max 18 words.
- Scene 1 is a strong hook that makes people stay. Last scene is a short call to follow.
- Only state facts you are certain are true. No guarantees, no investment/medical advice.
- "keyword" is a 1-3 word ENGLISH search term for matching stock footage (concrete and visual).
- title max 70 chars. description max 300 chars. hashtags: 5-8 words without the # sign.
Return JSON: {{"title": str, "description": str, "hashtags": [str], "scenes": [{{"text": str, "keyword": str}}]}}"""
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

    await edge_tts.Communicate(text, voice, rate=rate).save(str(path))


def make_voice(text, cfg, path, offline):
    if offline:  # silent placeholder, ~2.7 words/sec
        secs = max(1.5, len(text.split()) / 2.7)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{secs:.2f}", str(path)])
    else:
        asyncio.run(_tts(text, cfg["voice"], cfg.get("voice_rate", "+0%"), path))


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


def fetch_ai_image(keyword, dest, used):
    """Key-free AI picture that matches the scene (Pollinations)."""
    import urllib.parse

    prompt = f"{keyword}, cinematic photo, dramatic lighting, vertical, ultra detailed, no text"
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt)
    for attempt in range(3):
        try:
            resp = requests.get(
                url,
                params={"width": 1080, "height": 1920, "nologo": "true", "seed": random.randint(1, 10**6), "model": "flux"},
                headers={"User-Agent": "autoreels/1.0"},
                timeout=120,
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


# ---------------------------------------------------------------- render
def render_scene(idx, scene, cfg, offline, used):
    audio = TMP / f"a{idx}.mp3"
    make_voice(scene["text"], cfg, audio, offline)
    dur = duration(audio) + 0.3

    clip = TMP / f"c{idx}.mp4"
    have_clip = (not offline) and fetch_clip(scene.get("keyword", "nature"), clip, used)
    img = TMP / f"i{idx}.img"
    kw = scene.get("keyword", "nature")
    have_img = (not have_clip) and (not offline) and (fetch_ai_image(kw, img, used) or fetch_image(kw, img, used))
    print(f"scene {idx}: voice {dur:.1f}s, background = {'video clip' if have_clip else 'photo' if have_img else 'GRADIENT (no picture found)'}", file=sys.stderr)
    if have_clip:
        src = ["-stream_loop", "-1", "-i", str(clip)]
    elif have_img:
        src = ["-loop", "1", "-framerate", "30", "-i", str(img)]
    else:  # fallback: animated gradient background
        colors = random.choice([("0x1d2671", "0xc33764"), ("0x0f2027", "0x2c5364"), ("0x41295a", "0x2f0743")])
        src = ["-f", "lavfi", "-i", f"gradients=s=1080x1920:c0={colors[0]}:c1={colors[1]}:speed=0.02:d={dur:.2f}"]

    cap = TMP / f"t{idx}.txt"
    cap.write_text("\n".join(textwrap.wrap(scene["text"], cfg.get("wrap", 24))), encoding="utf-8")
    font = cfg.get("font", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    zoom = "zoompan=z='min(1+0.0007*on,1.25)':d=1:s=1080x1920:fps=30," if have_img else ""
    vf = (
        "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
        + zoom + "fps=30,"
        "eq=brightness=-0.08,"
        f"drawtext=fontfile={font}:textfile={cap}:fontsize={cfg.get('font_size', 68)}:fontcolor=white:"
        "borderw=7:bordercolor=black:line_spacing=14:x=(w-text_w)/2:y=h*0.60"
    )
    out = TMP / f"s{idx}.mp4"
    run([
        "ffmpeg", "-y", *src, "-i", str(audio),
        "-vf", vf, "-af", "apad,aresample=44100", "-ac", "2",
        "-t", f"{dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", str(out),
    ])
    return out


def cmd_make(offline):
    cfg = load_cfg()
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(exist_ok=True)
    for f in TMP.glob("*"):
        f.unlink()
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else []

    data = SAMPLE if offline else gen_script(cfg, history)
    print("Title:", data["title"])

    used, parts = set(), []
    for i, sc in enumerate(data["scenes"]):
        parts.append(render_scene(i, sc, cfg, offline, used))

    lst = TMP / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    name = f"video_{os.environ.get('GITHUB_RUN_ID') or datetime.now().strftime('%Y%m%d%H%M%S')}.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(OUT / name)])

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
    video_url = os.environ["RAW_BASE_URL"].rstrip("/") + "/out/" + meta["file"]
    for _ in range(12):  # wait until the pushed file is publicly fetchable
        if requests.head(video_url, timeout=20).status_code == 200:
            break
        time.sleep(5)
    r = requests.post(
        f"{base}/{uid}/media",
        data={"media_type": "REELS", "video_url": video_url, "caption": meta["caption"], "share_to_feed": "true", "access_token": token},
        timeout=60,
    )
    not r.ok and print("IG ERROR", r.text, file=sys.stderr); r.raise_for_status()
    cid = r.json()["id"]
    for _ in range(40):
        s = requests.get(f"{base}/{cid}", params={"fields": "status_code", "access_token": token}, timeout=30).json()
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") == "ERROR":
            raise RuntimeError(f"Instagram processing failed: {s}")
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
