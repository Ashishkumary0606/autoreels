"""Run ONCE on your own computer to get a YouTube refresh token.

1. Download your OAuth 'Desktop app' client file from Google Cloud and save it here as client_secret.json
2. python get_youtube_token.py
3. Sign in with the Google account that owns your YouTube channel.
4. Copy the three printed values into GitHub Secrets.
"""
import json

from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(
    "client_secret.json", scopes=["https://www.googleapis.com/auth/youtube.upload"]
)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
cfg = json.load(open("client_secret.json"))["installed"]
print("\nYT_CLIENT_ID     =", cfg["client_id"])
print("YT_CLIENT_SECRET =", cfg["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
