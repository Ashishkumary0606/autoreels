"""YouTube comment replies with a human approval step.

python comments.py draft  -> finds new comments, writes AI draft replies to replies/pending.json and the run summary
python comments.py post   -> posts only the approved drafts (env APPROVE = "all" or numbers like "1,3")
"""
import json
import os
import sys
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).parent
DIR = ROOT / "replies"
DIR.mkdir(exist_ok=True)
PENDING = DIR / "pending.json"
HANDLED = DIR / "handled.json"
NL = chr(10)


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_COMMENTS_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.force-ssl"],
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def ask_gemini(prompt):
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    model = cfg.get("gemini_model", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    for i in range(6):
        r = requests.post(
            url,
            params={"key": os.environ["GEMINI_API_KEY"]},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.7}},
            timeout=60,
        )
        if r.ok:
            return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        time.sleep(10 * (i + 1))
    return "SKIP"


def draft():
    yt = youtube()
    me = yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    handled = set(load(HANDLED, []))
    resp = yt.commentThreads().list(
        part="snippet", allThreadsRelatedToChannelId=me, maxResults=50, order="time", textFormat="plainText"
    ).execute()
    out = []
    for it in resp.get("items", []):
        tid = it["id"]
        s = it["snippet"]["topLevelComment"]["snippet"]
        if tid in handled:
            continue
        if s.get("authorChannelId", {}).get("value") == me:
            continue
        if it["snippet"].get("totalReplyCount", 0) > 0:
            continue
        text = s["textDisplay"][:500]
        prompt = (
            "You write replies to YouTube comments for a small channel that posts short business and money stories. "
            "Reply in 1 or 2 short, warm, natural sentences, in the same language as the comment (Hinglish is fine). "
            "Thank them or answer simply. Never promise anything, never give investment advice, never include links. "
            "If the comment is spam, abusive, a scam, or asks for money or personal details, answer with exactly: SKIP" + NL + NL +
            "Comment: " + text
        )
        reply = ask_gemini(prompt)
        if reply.upper().startswith("SKIP"):
            handled.add(tid)
            continue
        out.append({"n": len(out) + 1, "thread_id": tid, "author": s["authorDisplayName"], "comment": text, "reply": reply[:300]})
        if len(out) >= 15:
            break
    PENDING.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    HANDLED.write_text(json.dumps(sorted(handled)), encoding="utf-8")
    lines = [f"## {len(out)} draft repl" + ("y" if len(out) == 1 else "ies") + " waiting for approval", ""]
    for p in out:
        lines += [f"**{p['n']}. {p['author']}** said: {p['comment']}", f"Draft reply: {p['reply']}", ""]
    if not out:
        lines.append("No new comments need a reply.")
    text_out = NL.join(lines)
    print(text_out)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        Path(summary).write_text(text_out, encoding="utf-8")


def post():
    yt = youtube()
    pend = load(PENDING, [])
    sel = os.environ.get("APPROVE", "").strip().lower().replace(" ", "")
    ok = {p["n"] for p in pend} if sel == "all" else {int(x) for x in sel.split(",") if x.isdigit()}
    handled = set(load(HANDLED, []))
    for p in pend:
        handled.add(p["thread_id"])
        if p["n"] in ok:
            yt.comments().insert(part="snippet", body={"snippet": {"parentId": p["thread_id"], "textOriginal": p["reply"]}}).execute()
            print("posted reply", p["n"], "to", p["author"])
    HANDLED.write_text(json.dumps(sorted(handled)), encoding="utf-8")
    PENDING.write_text("[]", encoding="utf-8")


if __name__ == "__main__":
    {"draft": draft, "post": post}[sys.argv[1]]()
