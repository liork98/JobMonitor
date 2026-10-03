import requests, json, os

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
STATE_FILE = "seen_jobs.json"
CONFIG_FILE = "companies.json"

# 1. Load seen jobs
if os.path.exists(STATE_FILE):
    with open(STATE_FILE, "r") as f:
        seen_jobs = set(json.load(f))
else:
    seen_jobs = set()

# 2. Load the list of companies
if os.path.exists(CONFIG_FILE):
    with open(CONFIG_FILE, "r") as f:
        companies = json.load(f)
else:
    print(f"Error: {CONFIG_FILE} not found!")
    exit(1)

current_jobs = []

# 3. Fetch jobs dynamically based on the ATS type
for company in companies:
    name = company["name"]
    company_id = company["id"]
    ats = company["ats"]

    if ats == "greenhouse":
        resp = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{company_id}/jobs")
        if resp.status_code == 200:
            for job in resp.json().get("jobs", []):
                current_jobs.append({
                    "id": str(job["id"]),
                    "title": f"[{name.upper()}] {job['title']}",
                    "location": job.get("location", {}).get("name", "N/A"),
                    "url": job["absolute_url"]
                })

    elif ats == "comeet":
        resp = requests.get(f"https://www.comeet.co/careers-api/2.0/company/{company_id}/positions")
        if resp.status_code == 200:
            for job in resp.json():
                current_jobs.append({
                    "id": job["uid"],
                    "title": f"[{name.upper()}] {job['name']}",
                    "location": job.get("location", {}).get("name", "N/A"),
                    "url": job.get("url_active_page", job.get("url_comeet_hosted_page", "No URL provided"))
                })

# 4. Compare and Notify
new_discoveries = False
for job in current_jobs:
    if job["id"] not in seen_jobs:
        msg = f"🚨 New Role: {job['title']}\n📍 {job['location']}\n🔗 {job['url']}"

        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": msg}
        )
        seen_jobs.add(job["id"])
        new_discoveries = True

# 5. Save state
if new_discoveries:
    with open(STATE_FILE, "w") as f:
        json.dump(list(seen_jobs), f)