"""Job Monitor: notify a Telegram group when tracked companies post new positions.

Companies are listed by name in companies.txt (or added from Telegram with /add); the job board
for each one is detected automatically and cached in state.json.

    python main.py                  # one monitoring run (what GitHub Actions does)
    python main.py --check "Wiz"    # test detection for a company locally, no Telegram, no state change
    python main.py --serve          # open the dashboard website at http://localhost:8000
"""
import html
import json
import os
import re
import sys
import time

import requests

import ats
import custom_page
import dashboard

RUN_STARTED = time.monotonic()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
COMPANIES_FILE = "companies.txt"
STATE_FILE = "state.json"
FAILURE_ALERT_THRESHOLD = 3  # consecutive failed runs, over at least FAILURE_ALERT_AFTER, before warning in Telegram
FAILURE_ALERT_AFTER = 75 * 60  # seconds a company must keep failing: runs are every 5 minutes, blips are common
RETRY_UNRESOLVED_AFTER = 24 * 3600  # seconds before re-trying detection for a company that wasn't found
FORGET_CLOSED_AFTER = 75 * 60  # seconds a custom page's role must be gone before the same title counts as new again
CHANGE_HOLDS_FOR = 20 * 60  # seconds a page change must last before it's reported, so banners don't send alerts
CHANGE_ALERT_EVERY = 6 * 3600  # at most one "page changed" alert per company in this time
RESOLVE_BUDGET = 4 * 60  # seconds of a run for detecting new companies, the rest wait for the next run
BROWSER_BUDGET = 8 * 60  # seconds into a run after which remaining Chrome checks wait for the next run
RECENT_DAYS = 30  # how long new roles stay in the dashboard's "recently posted" log

HELP = (
    "🤖 <b>Job Monitor</b>\n\n"
    "➕ /add Wiz – start tracking a company\n"
    "🔗 /add Wiz https://… – use a specific careers page\n"
    "➖ /remove Wiz – stop tracking\n"
    "📋 /list – see what's tracked"
)
MAX_MESSAGE = 3800  # Telegram's limit is 4096 characters
MAX_NAME = 100  # characters in a company name
TELEGRAM_ATTEMPTS = 3
TELEGRAM_TIMEOUT = 15  # seconds
OUTBOX_MAX = 50  # unsent messages kept for the next run


# ---------------------------------------------------------------- telegram

outbox = []  # messages Telegram didn't take: saved in state.json and sent on the next run
telegram_down = False


def telegram(method, **payload):
    """Call the Bot API. None means Telegram couldn't be reached: that must never end the run."""
    global telegram_down
    if not TELEGRAM_TOKEN or telegram_down:
        return None
    for attempt in range(1, TELEGRAM_ATTEMPTS + 1):
        wait = 2 * attempt
        try:
            resp = requests.post(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}", json=payload,
                                 timeout=TELEGRAM_TIMEOUT)
            data = resp.json()
            if resp.status_code == 429:  # rate limited: Telegram tells us how long to wait
                wait = data.get("parameters", {}).get("retry_after", 5) + 1
                problem = "rate limited"
            elif resp.status_code >= 500:
                problem = f"HTTP {resp.status_code}"
            else:
                if not data.get("ok"):
                    print(f"Telegram {method} failed: {data}")
                return data
        except (requests.RequestException, ValueError) as e:
            problem = type(e).__name__  # never the message: it contains the URL, and so the bot token
        print(f"Telegram {method}: {problem} (attempt {attempt} of {TELEGRAM_ATTEMPTS})")
        if attempt < TELEGRAM_ATTEMPTS:
            time.sleep(wait)
    telegram_down = True  # don't spend the whole run waiting on it
    print("Telegram is unavailable: continuing, its part will be retried on the next run")
    return None


def notify(text):
    """Send an HTML-formatted message to the group (escape user/web text with esc())."""
    print(html.unescape(re.sub(r"<[^>]+>", "", text)), end="\n\n")
    if TELEGRAM_TOKEN and CHAT_ID:
        send(text)


def send(text):
    if telegram("sendMessage", chat_id=CHAT_ID, text=text, parse_mode="HTML", disable_web_page_preview=True) is None:
        outbox.append(text)
    else:
        time.sleep(1)  # stay under Telegram's group rate limit (20 msgs/min)


def send_outbox(state):
    """Deliver what the last run couldn't."""
    waiting = state.pop("outbox", [])
    if not (TELEGRAM_TOKEN and CHAT_ID):
        outbox.extend(waiting)
        return
    for text in waiting:
        send(text)


def esc(text):
    return html.escape(str(text or ""), quote=True)


def job_link(job):
    return f'<a href="{esc(job["url"])}">{esc(job["title"])}</a>'


def has_location(job):
    return job.get("location") and job["location"] != "N/A"


def notify_new_jobs(company, jobs):
    """One message per company: a single role gets its own card, several are listed together."""
    if len(jobs) == 1:
        job = jobs[0]
        notify(f"🆕 <b>{esc(company)}</b>\n{job_link(job)}" + (f"\n📍 {esc(job['location'])}" if has_location(job) else ""))
        return
    header = f"🆕 <b>{esc(company)}</b> · {len(jobs)} new roles"
    message = header
    for job in jobs:
        line = f"\n• {job_link(job)}" + (f" · 📍 {esc(job['location'])}" if has_location(job) else "")
        if len(message) + len(line) > MAX_MESSAGE:
            notify(message)
            message = header + " (cont.)"
        message += line
    notify(message)


def telegram_length(text):
    return len(text.encode("utf-16-le")) // 2  # Telegram counts most emoji as 2 characters


def notify_list(header, lines):
    """Send as many messages as the list needs, breaking only between lines."""
    message, separator = header, "\n\n"
    for line in lines:
        if telegram_length(message + separator + line) > MAX_MESSAGE:
            notify(message)
            message, separator = header + " (cont.)", "\n\n"
        message += separator + line
        separator = "\n"
    notify(message)


# ---------------------------------------------------------------- companies file

BARE_LINK_RE = re.compile(r"((?:[a-z0-9-]+\.)+[a-z]{2,24})(?::\d+)?([/?#]\S*)?", re.I)


def is_link_without_scheme(token, name):
    """Is the last word of "/add <name> <word>" a link? Careful: "Booking.com" and "Sky.ai" are names too."""
    m = BARE_LINK_RE.fullmatch(token)
    if not m:
        return False
    host, path = m.groups()
    if path or host.lower().startswith("www."):
        return True
    squashed = re.sub(r"[^a-z0-9]", "", name.lower())
    return host == host.lower() and (host.startswith(("careers.", "career.", "jobs."))
                                     or len(squashed) > 1 and squashed in re.sub(r"[^a-z0-9]", "", host))


def parse_line(line):
    """'Name' or 'Name | https://careers-link' -> (name, url or None)."""
    line = re.sub(r"(^|\s)#.*$", "", line).strip()  # comments; a '#' inside a URL is kept
    if not line:
        return None
    if "|" in line:
        name, url = (p.strip() for p in line.split("|", 1))
        if BARE_LINK_RE.fullmatch(url):
            url = f"https://{url}"
        return name, url or None
    m = re.match(r"(.+?)\s+(https?://\S+)$", line, re.I)
    if m:
        return m.group(1).strip(), m.group(2)
    words = line.rsplit(None, 1)
    if len(words) == 2 and is_link_without_scheme(words[1], words[0]):
        return words[0], f"https://{words[1]}"
    return line, None


def parse_companies(lines):
    """One entry per company. If it's listed twice, the last line wins, as it does with /add."""
    return list({key(c[0]): c for c in map(parse_line, lines) if c and c[0]}.values())


def companies_to_add(text):
    """The valid companies in an /add message: one per line, and a link may be on the line below its name."""
    entries = []
    for line in (l.strip() for l in text.splitlines()):
        if entries and (re.match(r"(https?://|www\.|\|)", line, re.I) or entries[-1].endswith("|")):
            entries[-1] += f" {line}"
        elif line:
            entries.append(line)
    companies = []
    for company in filter(None, map(parse_line, entries)):
        name, url = company
        # Only save what will read back the same from companies.txt.
        if name and len(name) <= MAX_NAME and parse_line(f"{name} | {url}" if url else name) == company:
            companies.append(company)
    return companies


def load_companies():
    if not os.path.exists(COMPANIES_FILE):
        return []
    return parse_companies(read_companies_file().splitlines())


def read_companies_file():
    """companies.txt as text, also when an editor on Windows saved it in another encoding."""
    with open(COMPANIES_FILE, "rb") as f:
        data = f.read()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    for encoding in ("utf-8-sig", "cp1255"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", "replace")


def key(name):
    return name.strip().lower()


def add_company(name, url):
    lines = read_companies_file().splitlines() if os.path.exists(COMPANIES_FILE) else []
    lines = [l for l in lines if not (parse_line(l) and key(parse_line(l)[0]) == key(name))]
    lines.append(f"{name} | {url}" if url else name)
    with open(COMPANIES_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def remove_company(name):
    lines = read_companies_file().splitlines() if os.path.exists(COMPANIES_FILE) else []
    kept = [l for l in lines if not (parse_line(l) and key(parse_line(l)[0]) == key(name))]
    with open(COMPANIES_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(kept) + "\n")
    return len(kept) != len(lines)


# ---------------------------------------------------------------- state

def load_state():
    state = {}
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            try:
                state = json.load(f)
            except ValueError as e:
                raise SystemExit(f"{STATE_FILE} is damaged ({e}). On GitHub, open the file's History and restore "
                                 f"the last good version") from None
    state.setdefault("telegram_offset", 0)
    state.setdefault("companies", {})  # key -> {name, url, board, error, seen, jobs, failures, checked_at}
    state.setdefault("recent", [])  # new roles announced in the last RECENT_DAYS days
    return state


def save_state(state):
    if outbox:
        state["outbox"] = outbox[-OUTBOX_MAX:]
    else:
        state.pop("outbox", None)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")


# ---------------------------------------------------------------- telegram commands

def process_commands(state):
    """Apply /add, /remove, /list messages sent to the group since the last run."""
    if not (TELEGRAM_TOKEN and CHAT_ID):
        return
    data = telegram("getUpdates", offset=state["telegram_offset"], timeout=0, allowed_updates=["message"])
    for update in (data or {}).get("result", []):
        state["telegram_offset"] = update["update_id"] + 1
        msg = update.get("message") or {}
        if str(msg.get("chat", {}).get("id")) != str(CHAT_ID):
            continue  # only accept commands from our own group
        text = (msg.get("text") or "").strip()
        m = re.match(r"^/(\w+)(?:@\w+)?\s*(.*)$", text, re.S)
        if not m:
            continue
        command, arg = m.group(1).lower(), m.group(2).strip()

        try:
            handle_command(state, command, arg)
        except Exception as e:  # noqa: BLE001 - one bad message must never stop the monitor
            print(f"Telegram: /{command} failed: {type(e).__name__}: {e}")
            notify(f"⚠️ Couldn't process /{esc(command[:30])}. See /help for the format")


def handle_command(state, command, arg):
    if command == "add" and arg:
        companies = companies_to_add(arg)
        if not companies:
            notify(f"🤷 Couldn't read a company name in that /add\n\n{HELP}")
        for name, url in companies:
            add_company(name, url)
            state["companies"].pop(key(name), None)  # force fresh detection
            print(f"Telegram: add {name} {url or ''}")
    elif command == "remove" and arg:
        removed = remove_company(arg)
        state["companies"].pop(key(arg), None)
        notify(f"🗑 Removed <b>{esc(arg)}</b>" if removed else f"🤷 <b>{esc(arg)}</b> isn't on the list")
    elif command == "list":
        lines = []
        for name, url in load_companies():
            entry = state["companies"].get(key(name), {})
            label = esc(name[:MAX_NAME])
            if entry.get("error"):
                lines.append(f"❌ {label} · not found")
            elif entry.get("board"):
                roles = f" · {len(entry['jobs'])} roles" if entry.get("jobs") is not None else ""
                lines.append(f"✅ {label}{roles}")
            else:
                lines.append(f"⏳ {label} · setting up")
        if lines:
            notify_list(f"📋 <b>Tracking {len(lines)} companies</b>", lines)
        else:
            notify("📋 No companies yet. Add one with /add")
    elif command in ("help", "start", "add", "remove"):
        notify(HELP)


# ---------------------------------------------------------------- monitoring

def link_problem(error):
    if isinstance(error, requests.HTTPError) and error.response is not None:
        status = error.response.status_code
        hint = " (the website blocks automated visitors)" if status in (401, 403) else ""
        return f"the site answered HTTP {status}{hint}"
    if isinstance(error, requests.RequestException):
        return "couldn't connect to the site"
    return str(error)[:300]


def only_fake_jobs(entry):
    """A page saved before non-job links were filtered, whose only "jobs" were pages like Benefits: detect it again."""
    board, seen = entry.get("board") or {}, entry.get("seen")
    return bool(board.get("ats") == "page" and seen and not entry.get("filtered")
                and all(map(ats.is_not_a_job, seen)))


def resolve_new(state, companies):
    """Detect boards for companies that are new, changed in companies.txt, or not found for a day."""
    deadline = time.monotonic() + RESOLVE_BUDGET
    for name, url in companies:
        entry = state["companies"].get(key(name))
        retry = bool(entry) and "error" in entry and time.time() - entry.get("error_at", 0) > RETRY_UNRESOLVED_AFTER
        if entry and entry.get("url") == url and not retry and not only_fake_jobs(entry):
            continue
        if time.monotonic() > deadline:
            print(f"{name}: will be set up on the next run")
            continue
        print(f"Resolving {name} ...")
        entry = {"name": name, "url": url, "seen": [], "failures": 0}
        state["companies"][key(name)] = entry
        try:
            board, count = ats.resolve(name, url)
            entry["board"] = board
            entry["seeding"] = True
            if board["ats"] == "page":
                entry["filtered"] = True  # detected with non-job pages filtered out, see only_fake_jobs
                entry["upgrade_tried"] = True
            elif board["ats"] == "custom":
                entry["reader"] = custom_page.READER_VERSION
            source = ats.ATS_NAMES.get(board["ats"], board["ats"])
            message = (f"✅ Now tracking <b>{esc(name)}</b>\n"
                       f'💼 {count} open roles · <a href="{esc(ats.board_url(board))}">{esc(source)}</a>')
            if board["ats"] == "custom" and not count:
                message += "\n👀 No roles recognized right now. I'll alert you when one appears or the page changes"
            elif board["ats"] == "custom":
                message += "".join(f"\n• {esc(job['title'][:80])}" for job in ats.fetch_jobs(board)[:5])
                message += f"\n…and {count - 5} more" if count > 5 else ""
            notify(message)
        except Exception as e:  # noqa: BLE001 - report any failure to the user rather than crash the run
            entry["error"], entry["error_at"] = str(e), time.time()
            if retry:
                print(f"{name}: still not found: {e}")  # already reported once, don't repeat daily
            elif url:  # they already sent a link: say what's wrong with it
                notify(f"❌ Couldn't track <b>{esc(name)}</b> from that link\n"
                       f"Reason: {esc(link_problem(e))}")
            else:
                notify(f"❌ Couldn't find <b>{esc(name)}</b>'s careers page\n"
                       f"👉 Send the link: /add {esc(name)} https://…")


def track_custom_page(name, entry, jobs, seeding):
    """Custom pages have no posting IDs, and roles can't always be recognized on them."""
    now = time.time()
    # IDs are titles, so forget roles that closed: otherwise a re-opened role would never be announced.
    open_ids = {j["id"] for j in jobs}
    absent = {i: t for i, t in entry.get("absent_since", {}).items() if i not in open_ids}
    if jobs or jobs.says_no_openings:  # an unexplained empty page is a bad load, not every role closing
        for job_id in entry["seen"]:
            if job_id not in open_ids:
                absent.setdefault(job_id, now)
        forgotten = {i for i, t in absent.items() if now - t >= FORGET_CLOSED_AFTER}
        entry["seen"] = [i for i in entry["seen"] if i not in forgotten]
        absent = {i: t for i, t in absent.items() if i not in forgotten}
    entry["absent_since"] = absent
    entry.pop("absent", None)  # counted runs before runs became this frequent

    # With no recognizable roles, report changes to the page. A change must last a while, so that
    # rotating banners and one-off glitches don't send alerts.
    current = jobs.fingerprint
    last_role_closed = not jobs and jobs.says_no_openings and bool(entry.get("jobs"))
    if seeding or jobs or last_role_closed or "page_hash" not in entry or current == entry["page_hash"]:
        entry["page_hash"] = current
        entry.pop("page_hash_pending", None)
        entry.pop("pending_since", None)
    elif current != entry.get("page_hash_pending"):
        entry["page_hash_pending"], entry["pending_since"] = current, now
    elif (now - entry.get("pending_since", 0) >= CHANGE_HOLDS_FOR
          and now - entry.get("change_alert_at", 0) >= CHANGE_ALERT_EVERY):
        notify(f"👀 <b>{esc(name)}</b>'s careers page changed\n"
               f'<a href="{esc(ats.board_url(entry["board"]))}">Have a look</a>, there may be a new role')
        entry["page_hash"], entry["change_alert_at"] = current, now
        entry.pop("page_hash_pending")
        entry.pop("pending_since", None)


def prepare_browser_check(name, entry):
    """Bring companies saved by older versions up to the current page reader, without re-announcing their roles."""
    board = entry["board"]
    if board["ats"] == "page" and not entry.get("upgrade_tried"):
        entry["upgrade_tried"] = True
        try:
            better, count = ats.custom_page.detect(board["url"], lambda html: None)
        except Exception as e:  # noqa: BLE001 - it keeps working the way it did
            print(f"{name}: keeping the simple page check: {e}")
            return
        if count:
            entry["board"], entry["seeding"] = better, True
            entry["reader"] = custom_page.READER_VERSION
    elif board["ats"] == "custom" and entry.get("reader") != custom_page.READER_VERSION:
        entry["seeding"], entry["reader"] = True, custom_page.READER_VERSION


def check_order(state, companies):
    """API boards first; then the slow Chrome checks, least recently tried first so that none is starved."""
    entry = lambda company: state["companies"].get(key(company[0]), {})
    uses_browser = lambda company: (entry(company).get("board") or {}).get("ats") == "custom"
    return sorted(companies, key=lambda c: (True, entry(c).get("tried_at", 0)) if uses_browser(c) else (False, 0))


def check_jobs(state, companies):
    deadline = RUN_STARTED + BROWSER_BUDGET
    for name, _ in check_order(state, companies):
        entry = state["companies"].get(key(name), {})
        board = entry.get("board")
        if not board:
            continue
        if board["ats"] in ("page", "custom"):
            if board["ats"] == "custom" and time.monotonic() > deadline:
                print(f"{name}: out of time, will be checked first on the next run")
                continue
            prepare_browser_check(name, entry)
            board = entry["board"]
            if board["ats"] == "custom":
                entry["tried_at"] = time.time()
        try:
            jobs = ats.fetch_jobs(board)
        except Exception as e:  # noqa: BLE001
            entry["failures"] = entry.get("failures", 0) + 1
            entry.setdefault("failing_since", time.time())
            print(f"{name}: fetch failed ({entry['failures']}x): {e}")
            if (entry["failures"] >= FAILURE_ALERT_THRESHOLD and not entry.get("failure_alerted")
                    and time.time() - entry["failing_since"] >= FAILURE_ALERT_AFTER):
                entry["failure_alerted"] = True
                notify(f"⚠️ <b>{esc(name)}</b>'s careers page isn't responding\n"
                       f"👉 If it moved: /add {esc(name)} https://…")
            continue
        if entry.pop("failure_alerted", False):
            notify(f"✅ <b>{esc(name)}</b> is back online")
        entry["failures"] = 0
        entry.pop("failing_since", None)
        now = time.time()
        entry["checked_at"] = now

        seen = set(entry.get("seen", []))
        new_jobs = [j for j in jobs if j["id"] not in seen]
        # First run for a company: remember its existing jobs without spamming the group.
        seeding = entry.pop("seeding", False)
        if seeding:
            print(f"{name}: {len(jobs)} jobs, recorded as already seen")
        else:
            if new_jobs:
                notify_new_jobs(name, new_jobs)
            state["recent"] += [{**job, "company": name, "found_at": now} for job in new_jobs]
            print(f"{name}: {len(jobs)} jobs, {len(new_jobs)} new")
        entry["seen"] = sorted(seen | {j["id"] for j in jobs})
        if board["ats"] == "custom":
            track_custom_page(name, entry, jobs, seeding)

        # Snapshot of currently open roles for the dashboard; first_seen is None for roles open before tracking.
        first_seen = {j["id"]: j.get("first_seen") for j in entry.get("jobs", [])}
        new_ids = set() if seeding else {j["id"] for j in new_jobs}
        entry["jobs"] = [{**j, "first_seen": now if j["id"] in new_ids else first_seen.get(j["id"])} for j in jobs]


def check_now(text):
    """Try a company or link right now: prints every role found. No Telegram, no state change."""
    text = text.strip()
    if re.fullmatch(r"https?://\S+|(www\.)?[\w.-]+\.[a-z]{2,}/\S*|www\.\S+", text, re.I):  # just a link
        url = text if re.match(r"https?://", text, re.I) else f"https://{text}"
        name = re.sub(r"^https?://(www\.)?|/.*$", "", url, flags=re.I)
    else:
        parsed = parse_line(text)
        if not parsed:
            raise SystemExit('Give a company or a link: python main.py --check "Remilk https://www.remilk.com/careers"')
        name, url = parsed
    started, lines = time.monotonic(), []
    try:
        board, count = ats.resolve(name, url)
        jobs = ats.fetch_jobs(board)
    except Exception as e:  # noqa: BLE001 - this is a diagnosis, show the reason
        lines, ok = [f"FAILED {name}: {link_problem(e)}"], False
    else:
        lines, ok = [f"OK {name}: {len(jobs)} open roles via {ats.ATS_NAMES.get(board['ats'])} {ats.board_url(board)}"], True
        lines += [f"  - {j['title']} | {j['location']} | {j['url']}" for j in jobs]
        if not jobs and board["ats"] == "custom":
            lines.append("  The page says there are no openings." if jobs.says_no_openings else
                         "  No roles recognized. If the page does show roles, the monitor will only alert on page changes.")
    lines.append(f"Took {time.monotonic() - started:.1f}s")
    print("\n".join(lines))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("~~~text\n" + "\n".join(lines).replace("~~~", "~ ~ ~") + "\n~~~\n")
    return ok


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # Hebrew and emoji on Windows terminals
    if sys.argv[1:2] == ["--check"]:
        sys.exit(0 if check_now(" ".join(sys.argv[2:])) else 1)

    if sys.argv[1:2] == ["--serve"]:
        dashboard.serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
        return

    if not (TELEGRAM_TOKEN and CHAT_ID):
        print("TELEGRAM_TOKEN / CHAT_ID not set: printing notifications instead of sending them.\n")

    state = load_state()
    send_outbox(state)
    process_commands(state)
    save_state(state)  # don't re-process commands if a later step crashes

    companies = load_companies()
    current = {key(n) for n, _ in companies}
    state["companies"] = {k: v for k, v in state["companies"].items() if k in current}

    resolve_new(state, companies)
    check_jobs(state, companies)
    state["recent"] = [j for j in state["recent"] if time.time() - j["found_at"] < RECENT_DAYS * 86400]
    state["last_run"] = time.time()
    save_state(state)


if __name__ == "__main__":
    main()
