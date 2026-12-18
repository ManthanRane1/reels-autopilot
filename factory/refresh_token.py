"""Print a refreshed long-lived Instagram token (the workflow stores it back as a secret)."""
import os, sys, requests
r = requests.get('https://graph.instagram.com/refresh_access_token',
                 params={'grant_type': 'ig_refresh_token', 'access_token': os.environ['IG_TOKEN']}, timeout=60)
d = r.json()
if 'access_token' not in d:
    sys.exit(f'refresh failed: {d}')
print(d['access_token'])
