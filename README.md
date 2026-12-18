# AutoReels: free daily video to YouTube Shorts + Instagram Reels

Every day GitHub Actions (free) runs: Gemini writes a script, Edge TTS voices it, Pexels stock footage plus captions
become a 1080x1920 video, and it is uploaded to YouTube and Instagram. Cost: Rs 0.

## Setup
1. Repo must stay **public** (Instagram fetches the video from a public URL). Settings > Actions > General > Workflow permissions > Read and write.
2. Secrets (Settings > Secrets and variables > Actions): GEMINI_API_KEY, PEXELS_API_KEY, YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, IG_USER_ID, IG_ACCESS_TOKEN.
3. YouTube: enable YouTube Data API v3, create a Desktop OAuth client, publish the consent screen to "In production",
   then run get_youtube_token.py once on your computer. API uploads stay private until Google approves the API audit form.
4. Instagram: Creator/Business account linked to a Facebook Page, Meta developer app with instagram_content_publish.
5. Edit config.yaml (niche, language, voice). Test with Actions > daily-video > Run workflow. It then runs daily at 09:00 IST.

## Local test
pip install -r requirements.txt, then: python main.py make --offline

## Notes
Fully automatic AI videos can be demonetized under YouTube's mass-produced content policy: keep a distinct niche and review output.
No background music is added on purpose (copyright). Avoid finance and health advice topics.
