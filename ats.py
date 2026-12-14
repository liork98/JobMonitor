"""Applicant-tracking-system (ATS) support: fetching jobs and auto-detecting a company's board.

A "board" is a small dict that identifies where a company's jobs live, e.g.
    {"ats": "greenhouse", "id": "wizinc"}
    {"ats": "workday", "host": "nvidia.wd5.myworkdayjobs.com", "tenant": "nvidia", "site": "NVIDIAExternalCareerSite"}
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse, parse_qs

import requests

TIMEOUT = 20
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; JobMonitor/2.0)"}
WORKDAY_MAX_PAGES = 5  # Workday lists newest first; 5 pages x 20 = the 100 newest postings

session = requests.Session()
session.headers.update(HEADERS)


def _request(method, url, **kwargs):
    """HTTP request that backs off and retries when the server rate-limits us or hiccups."""
    for attempt in range(4):
        resp = session.request(method, url, timeout=TIMEOUT, **kwargs)
        if resp.status_code not in (429, 502, 503, 504) or attempt == 3:
            resp.raise_for_status()
            return resp
        retry_after = resp.headers.get("Retry-After", "")
        time.sleep(min(int(retry_after), 30) if retry_after.isdigit() else 2 ** (attempt + 1))


def _get_json(url, **kwargs):
    return _request("GET", url, **kwargs).json()


def _job(job_id, title, location, url):
    return {"id": str(job_id), "title": (title or "").strip(), "location": location or "N/A", "url": url}


# ---------------------------------------------------------------- fetchers

def fetch_greenhouse(board):
    data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{board['id']}/jobs")
    return [_job(j["id"], j["title"], (j.get("location") or {}).get("name"), j["absolute_url"])
            for j in data.get("jobs", [])]


def fetch_lever(board):
    data = _get_json(f"https://api.lever.co/v0/postings/{board['id']}", params={"mode": "json"})
    return [_job(j["id"], j["text"], (j.get("categories") or {}).get("location"), j["hostedUrl"]) for j in data]


def fetch_ashby(board):
    data = _get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board['id']}")
    return [_job(j["id"], j["title"], j.get("location"), j["jobUrl"]) for j in data.get("jobs", [])]


def fetch_workable(board):
    data = _get_json(f"https://apply.workable.com/api/v1/widget/accounts/{board['id']}")
    return [_job(j["shortcode"], j["title"], ", ".join(filter(None, [j.get("city"), j.get("country")])), j["url"])
            for j in data.get("jobs", [])]


def fetch_recruitee(board):
    data = _get_json(f"https://{board['id']}.recruitee.com/api/offers/")
    return [_job(j["id"], j["title"], j.get("location"), j["careers_url"]) for j in data.get("offers", [])]


def fetch_smartrecruiters(board):
    jobs, offset = [], 0
    while True:
        data = _get_json(f"https://api.smartrecruiters.com/v1/companies/{board['id']}/postings",
                         params={"limit": 100, "offset": offset})
        for j in data.get("content", []):
            loc = j.get("location") or {}
            jobs.append(_job(j["id"], j["name"], ", ".join(filter(None, [loc.get("city"), loc.get("country")])),
                             f"https://jobs.smartrecruiters.com/{board['id']}/{j['id']}"))
        offset += 100
        if offset >= data.get("totalFound", 0):
            return jobs


def fetch_comeet(board):
    data = _get_json(f"https://www.comeet.co/careers-api/2.0/company/{board['uid']}/positions",
                     params={"token": board["token"]})
    return [_job(j["uid"], j["name"], (j.get("location") or {}).get("name"),
                 j.get("url_active_page") or j.get("url_comeet_hosted_page")) for j in data]


def fetch_workday(board):
    api = f"https://{board['host']}/wday/cxs/{board['tenant']}/{board['site']}/jobs"
    jobs = []
    for page in range(WORKDAY_MAX_PAGES):
        resp = _request("POST", api, json={"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": ""})
        postings = resp.json().get("jobPostings", [])
        for j in postings:
            path = j["externalPath"]
            jobs.append(_job(path, j["title"], j.get("locationsText"), f"https://{board['host']}/{board['site']}{path}"))
        if len(postings) < 20:
            break
    return jobs


FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "workable": fetch_workable,
    "recruitee": fetch_recruitee,
    "smartrecruiters": fetch_smartrecruiters,
    "comeet": fetch_comeet,
    "workday": fetch_workday,
}


def fetch_jobs(board):
    return FETCHERS[board["ats"]](board)


def board_url(board):
    """Human-facing link to the board, for Telegram messages."""
    ats = board["ats"]
    if ats == "greenhouse":
        return f"https://job-boards.greenhouse.io/{board['id']}"
    if ats == "lever":
        return f"https://jobs.lever.co/{board['id']}"
    if ats == "ashby":
        return f"https://jobs.ashbyhq.com/{board['id']}"
    if ats == "workable":
        return f"https://apply.workable.com/{board['id']}"
    if ats == "recruitee":
        return f"https://{board['id']}.recruitee.com"
    if ats == "smartrecruiters":
        return f"https://jobs.smartrecruiters.com/{board['id']}"
    if ats == "comeet":
        return board.get("page") or f"https://www.comeet.com/jobs/{board['uid']}"
    if ats == "workday":
        return f"https://{board['host']}/{board['site']}"
    return ""


# ---------------------------------------------------------------- detection from a URL

URL_PATTERNS = [
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)")),
    ("greenhouse", re.compile(r"boards-api\.greenhouse\.io/v1/boards/([A-Za-z0-9_-]+)")),
    ("lever", re.compile(r"jobs\.lever\.co/([A-Za-z0-9_.-]+)")),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)")),
    ("workable", re.compile(r"apply\.workable\.com/([A-Za-z0-9_-]+)")),
    ("recruitee", re.compile(r"([A-Za-z0-9-]+)\.recruitee\.com")),
    ("smartrecruiters", re.compile(r"(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_-]+)")),
]
COMEET_RE = re.compile(r"comeet\.(?:com|co)/jobs/([A-Za-z0-9_.-]+)/([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})")
WORKDAY_RE = re.compile(r"([A-Za-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)")
COMEET_TOKEN_RES = [
    re.compile(r"""["']?token["']?\s*[:=]\s*["']([A-Za-z0-9]{16,})["']"""),
    re.compile(r"[?&]token=([A-Za-z0-9]{16,})"),
]


def _comeet_board(match, text_with_token=""):
    slug, uid = match.group(1), match.group(2).upper()
    page = f"https://www.comeet.com/jobs/{slug}/{uid}"
    token = None
    for source in (text_with_token, None):
        if source is None:
            source = _request("GET", page).text
        for regex in COMEET_TOKEN_RES:
            m = regex.search(source)
            if m:
                token = m.group(1)
                break
        if token:
            break
    if not token:
        raise LookupError(f"found Comeet board {page} but could not read its API token. "
                          f"Add it manually: <name> | {page}?token=<TOKEN>")
    return {"ats": "comeet", "uid": uid, "token": token, "page": page}


def board_from_text(text):
    """Find an ATS board referenced in a URL or an HTML page. Returns a board dict or None."""
    m = WORKDAY_RE.search(text)
    if m:
        tenant, wd, site = m.groups()
        return {"ats": "workday", "host": f"{tenant}.{wd}.myworkdayjobs.com", "tenant": tenant, "site": site}
    m = COMEET_RE.search(text)
    if m:
        return _comeet_board(m, text)
    for ats, regex in URL_PATTERNS:
        m = regex.search(text)
        if m and m.group(1).lower() not in {"embed", "api", "www", "jobs", "v1"}:
            return {"ats": ats, "id": m.group(1)}
    return None


def board_from_url(url):
    """Resolve a URL: either a direct ATS link, or a company careers page that links/embeds one."""
    board = board_from_text(url)
    if board:
        return board
    board = board_from_text(_request("GET", url).text)
    if not board:
        raise LookupError(f"no supported job board found on {url}")
    return board


# ---------------------------------------------------------------- detection from a name

PROBE_ORDER = ["greenhouse", "lever", "ashby", "workable", "recruitee"]


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slug_candidates(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    tlds = {"com", "io", "ai", "co", "il", "net", "org", "inc", "ltd"}
    core = [w for w in words if w not in tlds] or words
    joined, full = "".join(core), "".join(words)
    candidates = [full, joined, "-".join(core), "_".join(core)]
    candidates += [joined + s for s in ("inc", "hq", "io", "ai", "careers", "jobs", "ltd", "com")]
    return list(dict.fromkeys(c for c in candidates if c))


def _probe(ats, slug):
    """Return (board, job_count, verified_name) if the slug exists on this ATS, else None."""
    board = {"ats": ats, "id": slug}
    try:
        jobs = fetch_jobs(board)
    except (requests.RequestException, ValueError, KeyError):
        return None
    name = None
    try:
        if ats == "greenhouse":
            name = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}").get("name")
        elif ats == "workable":
            name = _get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}").get("name")
    except (requests.RequestException, ValueError):
        pass
    return board, len(jobs), name


def detect_by_name(name):
    """Guess the company's board slug and probe the public ATS APIs. Returns (board, job_count)."""
    slugs = slug_candidates(name)
    # Workable/Recruitee rate-limit aggressively, so only try them with the plain name guesses.
    tasks = [(ats, slug) for i, slug in enumerate(slugs) for ats in PROBE_ORDER
             if i < 4 or ats in ("greenhouse", "lever", "ashby")]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda t: _probe(*t), tasks))

    target = _norm(name)
    hits = []
    for (ats, slug), result in zip(tasks, results):
        if not result:
            continue
        board, count, board_name = result
        name_matches = bool(board_name) and (_norm(board_name).startswith(target) or target.startswith(_norm(board_name)))
        # Suffixed guesses like "wizinc" only count as trustworthy when the board's own name matches.
        trusted = name_matches or slugs.index(slug) < 4
        # Companies often leave a stale, near-empty board behind when they switch ATS: prefer the busy one.
        score = (count > 0, trusted, count, -slugs.index(slug), -PROBE_ORDER.index(ats))
        hits.append((score, board, count))
    if not hits:
        raise LookupError(f"couldn't find a job board for '{name}'. Supported by name: "
                          f"{', '.join(PROBE_ORDER)}. For Comeet/Workday/others add a careers link: "
                          f"/add {name} https://...")
    hits.sort(key=lambda h: h[0], reverse=True)
    _, board, count = hits[0]
    return board, count


def resolve(name, url=None):
    """Resolve a company to a board. Returns (board, job_count)."""
    if url:
        board = board_from_url(url)
        return board, len(fetch_jobs(board))
    return detect_by_name(name)
