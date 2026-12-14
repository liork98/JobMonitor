"""Renders DASHBOARD.md: tracked companies, open roles and recently posted roles.

GitHub renders the file as a page, so it stays as private as the repo and needs no hosting.
"""
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import ats

DASHBOARD_FILE = "DASHBOARD.md"
TIMEZONE = ZoneInfo("Asia/Jerusalem")
RUN_MINUTES = (7, 37)  # keep in sync with the cron schedule in .github/workflows/scraper.yml
WEEK = 7 * 86400

ATS_NAMES = {
    "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable",
    "recruitee": "Recruitee", "smartrecruiters": "SmartRecruiters", "comeet": "Comeet",
    "workday": "Workday", "page": "Careers page",
}


def repo():
    if os.getenv("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    try:
        remote = subprocess.run(["git", "config", "--get", "remote.origin.url"],
                                capture_output=True, text=True).stdout.strip()
        return re.sub(r"^.*github\.com[:/]|\.git$", "", remote)
    except OSError:
        return ""


def url():
    return f"https://github.com/{repo()}/blob/{os.getenv('GITHUB_REF_NAME', 'master')}/{DASHBOARD_FILE}"


def _time(ts, fmt="%d %b %H:%M"):
    return datetime.fromtimestamp(ts, TIMEZONE).strftime(fmt) if ts else "—"


def _next_run(ts):
    t = datetime.fromtimestamp(ts, TIMEZONE).replace(second=0, microsecond=0)
    for step in range(1, 61):
        candidate = t + timedelta(minutes=step)
        if candidate.minute in RUN_MINUTES:
            return candidate.strftime("%H:%M")
    return "?"


def _cell(text):
    return " ".join(str(text or "—").split()).replace("|", "\\|")


def _link(text, href):
    text = _cell(text).replace("[", "(").replace("]", ")")
    return f"[{text}]({href})" if href else text


def _status(entry):
    if entry.get("error"):
        return "❌ Not found"
    if not entry.get("board"):
        return "⏳ Setting up"
    if entry.get("failures"):
        return f"⚠️ Failing ({entry['failures']} runs)"
    return f"✅ OK · {_time(entry.get('checked_at'), '%H:%M')}"


def render(state, companies):
    now = time.time()
    entries = [(name, state["companies"].get(name.strip().lower(), {})) for name, _ in companies]
    open_roles = sum(len(e.get("jobs", [])) for _, e in entries)
    recent = sorted(state.get("recent", []), key=lambda j: j["found_at"], reverse=True)
    new_this_week = sum(1 for j in recent if now - j["found_at"] < WEEK)
    last_run = state.get("last_run")
    checked = (f"**Last checked:** {_time(last_run, '%a %d %b, %H:%M')} (Israel time) · "
               f"next check around {_next_run(last_run)}  " if last_run else
               "**Last checked:** waiting for the first run (every 30 minutes)  ")

    out = [
        "# 📊 Job Monitor",
        "",
        checked,
        f"**{len(entries)}** companies · **{open_roles}** open roles · **{new_this_week}** new this week",
        "",
        "Manage companies in the Telegram group with `/add <company>`, `/remove <company>` and `/list`.",
        "",
    ]

    attention = []
    for name, e in entries:
        if e.get("error"):
            attention.append(f"> - **{name}**: couldn't find its careers page. "
                             f"Send `/add {name} <careers link>` in the group.")
        elif e.get("failures"):
            attention.append(f"> - **{name}**: board unreachable for {e['failures']} runs "
                             f"([{ATS_NAMES.get(e['board']['ats'])}]({ats.board_url(e['board'])})).")
    if attention:
        out += ["> [!WARNING]", "> **Needs attention**", *attention, ""]

    out += ["## 🆕 New roles (last 30 days)", ""]
    if recent:
        out += ["| Found | Company | Role | Location |", "|---|---|---|---|"]
        out += [f"| {_time(j['found_at'])} | {_cell(j['company'])} | {_link(j['title'], j['url'])} | "
                f"{_cell(j['location'])} |" for j in recent]
    else:
        out.append("_No new roles yet. New postings show up here and in Telegram._")
    out.append("")

    out += ["## 🏢 Companies", "",
            "| Company | Source | Open roles | New (7 days) | Latest new role | Status |",
            "|---|---|---:|---:|---|---|"]
    for name, e in entries:
        board = e.get("board")
        source = _link(ATS_NAMES.get(board["ats"], board["ats"]), ats.board_url(board)) if board else "—"
        jobs = e.get("jobs")
        new_dates = [j["first_seen"] for j in jobs or [] if j.get("first_seen")]
        week = sum(1 for t in new_dates if now - t < WEEK)
        out.append(f"| **{_cell(name)}** | {source} | {len(jobs) if jobs is not None else '—'} | "
                   f"{week if jobs is not None else '—'} | {_time(max(new_dates), '%d %b') if new_dates else '—'} | "
                   f"{_status(e)} |")
    out.append("")

    out += ["## 📋 Open roles", "", "Newest first. 🆕 marks roles posted in the last 7 days.", ""]
    for name, e in entries:
        jobs = sorted(e.get("jobs") or [], key=lambda j: (-(j.get("first_seen") or 0), j["title"].lower()))
        if not jobs:
            continue
        out += [f"<details><summary><b>{name}</b> · {len(jobs)} open roles</summary>", "",
                "| Role | Location | Spotted |", "|---|---|---|"]
        for j in jobs:
            seen = j.get("first_seen")
            badge = "🆕 " if seen and now - seen < WEEK else ""
            out.append(f"| {badge}{_link(j['title'], j['url'])} | {_cell(j['location'])} | "
                       f"{_time(seen, '%d %b') if seen else 'before tracking'} |")
        out += ["", "</details>", ""]

    out += ["---", f"_Updated automatically every 30 minutes by "
                   f"[GitHub Actions](https://github.com/{repo()}/actions)._", ""]
    return "\n".join(out)


def write(state, companies):
    with open(DASHBOARD_FILE, "w") as f:
        f.write(render(state, companies))
