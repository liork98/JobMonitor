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

# 2. Add the Greenhouse IDs of the companies you want to track
companies = [
    "appsflyer",
    "wiz",  # Example
    "monday",  # Example
    "gong"  # Example
]

current_jobs = []

# Fetch current jobs for each company in your list
for company in companies:
    resp = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{company}/jobs")

    if resp.status_code == 200:
        jobs = resp.json().get("jobs", [])
        # Prefix the job title with the company name so Telegram messages are clear
        for job in jobs:
            job["title"] = f"[{company.upper()}] {job['title']}"
        current_jobs.extend(jobs)
    else:
        print(f"Failed to fetch {company}. Double-check the company ID.")

# 3. Compare and Notify
new_discoveries = False
for job in current_jobs:
    job_id = str(job["id"])
    if job_id not in seen_jobs:
        msg = f"🚨 New Role: {job['title']}\n📍 {job.get('location', {}).get('name', 'N/A')}\n🔗 {job['absolute_url']}"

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