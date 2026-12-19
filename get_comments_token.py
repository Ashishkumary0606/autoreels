"""Run ONCE on your own computer to allow reading and replying to YouTube comments.

1. Put your OAuth client file in this folder, named client_secret.json
2. python get_comments_token.py
3. Sign in with the Google account that owns your YouTube channel and allow comment access.
4. Copy the printed value into a GitHub secret named YT_COMMENTS_REFRESH_TOKEN.
"""
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(
    "client_secret.json", scopes=["https://www.googleapis.com/auth/youtube.force-ssl"]
)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("")
print("YT_COMMENTS_REFRESH_TOKEN =", creds.refresh_token)
