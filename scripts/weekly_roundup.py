"""Weekly Snickurz roundup: email fans about anything released in the past 7 days.

1. Looks at every public MonuCore-Tech repo for GitHub Releases published
   in the last 7 days (drafts and pre-releases skipped). If none, stops.
2. Writes the roundup into the Snickurz GHL custom values
   (Latest Release Name / URL / Notes).
3. Adds the `release-notify` tag to every `snickurz-fans` contact (or one
   contact when TEST_EMAIL is set). The GHL workflow
   "Snickurz - New Release Announcement" sends the email, then removes the tag.

Needs GHL_TOKEN (Snickurz Private Integration key: contacts + custom values).
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

OWNER = "MonuCore-Tech"
GHL = "https://services.leadconnectorhq.com"
LOCATION_ID = "NZY3wplk0tTc22y9Dmey"  # Snickurz sub-account
CUSTOM_VALUES = {
    "name": ("0CQIQHZUMtDqDGVO6IKY", "Latest Release Name"),
    "url": ("inQQRDqstBgh9jFK1eSM", "Latest Release URL"),
    "notes": ("a1Af5EFRss06k78Ym0Nz", "Latest Release Notes"),
}
FAN_TAG = "snickurz-fans"
TRIGGER_TAG = "release-notify"
DAYS = int(os.environ.get("DAYS") or 7)

GHL_TOKEN = os.environ.get("GHL_TOKEN", "")
GH_TOKEN = os.environ.get("GITHUB_TOKEN", "")
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip().lower()


def request(method, url, headers, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            sys.exit(f"{method} {url} failed: {e.code} {e.read().decode()[:300]}")


def github(path):
    h = {"Accept": "application/vnd.github+json"}
    if GH_TOKEN:
        h["Authorization"] = f"Bearer {GH_TOKEN}"
    return request("GET", "https://api.github.com" + path, h)


def ghl(method, path, body=None):
    return request(method, GHL + path, {
        "Authorization": f"Bearer {GHL_TOKEN}",
        "Version": "2021-07-28",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }, body)


def plain(text, limit=220):
    text = re.sub(r"[#*_`>\[\]]", "", text or "")
    text = re.sub(r"\(https?://[^)]+\)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


# 1. What shipped this week?
since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=DAYS)
shipped = []
for repo in github(f"/users/{OWNER}/repos?type=owner&per_page=100"):
    if repo.get("private") or repo.get("archived") or repo.get("fork"):
        continue
    for rel in github(f"/repos/{OWNER}/{repo['name']}/releases?per_page=20"):
        if rel.get("draft") or rel.get("prerelease") or not rel.get("published_at"):
            continue
        published = dt.datetime.fromisoformat(rel["published_at"].replace("Z", "+00:00"))
        if published >= since:
            shipped.append({
                "name": rel.get("name") or f"{repo['name']} {rel['tag_name']}",
                "url": rel["html_url"],
                "notes": plain(rel.get("body")),
            })

if not shipped:
    print(f"Nothing released in the last {DAYS} days. No email this week.")
    sys.exit(0)

if not GHL_TOKEN:
    sys.exit("GHL_TOKEN secret is missing.")

names = ", ".join(r["name"] for r in shipped)
url = shipped[0]["url"] if len(shipped) == 1 else "https://snickurz.com"
notes = " ".join(
    f"{r['name']}: {r['notes'] or 'see what is new'} ({r['url']})." for r in shipped
)
print(f"{len(shipped)} release(s) this week: {names}")

# 2. Fill in what the email reads.
for key, value in (("name", names), ("url", url), ("notes", notes)):
    cv_id, cv_name = CUSTOM_VALUES[key]
    ghl("PUT", f"/locations/{LOCATION_ID}/customValues/{cv_id}", {"name": cv_name, "value": value})

# 3. Find fans.
fans, page = [], 1
while True:
    res = ghl("POST", "/contacts/search", {
        "locationId": LOCATION_ID,
        "page": page,
        "pageLimit": 100,
        "filters": [{"field": "tags", "operator": "contains", "value": [FAN_TAG]}],
    })
    batch = res.get("contacts", [])
    fans.extend(batch)
    if len(batch) < 100:
        break
    page += 1

if TEST_EMAIL:
    fans = [c for c in fans if (c.get("email") or "").lower() == TEST_EMAIL]
    if not fans:
        sys.exit(f"Test mode: no {FAN_TAG} contact with email {TEST_EMAIL}.")

print(f"Notifying {len(fans)} fan(s){' (test mode)' if TEST_EMAIL else ''}.")

# 4. Fire the email by re-adding the trigger tag.
for c in fans:
    ghl("DELETE", f"/contacts/{c['id']}/tags", {"tags": [TRIGGER_TAG]})
    ghl("POST", f"/contacts/{c['id']}/tags", {"tags": [TRIGGER_TAG]})
    time.sleep(0.15)

print("Done.")
