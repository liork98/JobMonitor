import requests, json, os

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
STATE_FILE = "seen_jobs.json"

# 1. Load previously seen job IDs
if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r") as f:
        seen_jobs = set(json.load(f))
else:
    seen_jobs = set()

# 2. Fetch current jobs (Greenhouse example)
company = "appsflyer"
resp = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs")
current_jobs = resp.json().get("jobs", [])

# 3. Compare and Notify
new_discoveries = False
for job in current_jobs:
    job_id = str(job["id"])
    if job_id not in seen_jobs:
        msg = f"🚨 New Role: {job['title']}\n🔗 {job['absolute_url']}"
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": msg}
        )
        seen_jobs.add(job_id)
        new_discoveries = True

# 4. Save state for the next run
if new_discoveries:
    with open(STATE_FILE, "w") as f:
        json.dump(list(seen_jobs), f)