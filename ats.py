"""Applicant-tracking-system (ATS) support: fetching jobs and auto-detecting a company's board.

A "board" is a small dict that identifies where a company's jobs live, e.g.
    {"ats": "greenhouse", "id": "wizinc"}
    {"ats": "workday", "host": "nvidia.wd5.myworkdayjobs.com", "tenant": "nvidia", "site": "NVIDIAExternalCareerSite"}
    {"ats": "page", "url": "https://example.com/careers"}   # company's own careers page, no ATS behind it
    {"ats": "custom", "url": "https://example.com/careers"}   # a page of any structure, see custom_page.py
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests

import custom_page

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


class _LinkParser(HTMLParser):
    """Collects (href, text) for every <a> tag."""

    def __init__(self):
        super().__init__()
        self.links, self._href, self._text, self._skip = [], None, [], 0

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []
        elif tag in ("style", "script", "svg"):
            self._skip += 1

    def handle_data(self, data):
        if self._href is not None and not self._skip:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag in ("style", "script", "svg"):
            self._skip = max(0, self._skip - 1)
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join(" ".join(self._text).split())))
            self._href = None


def page_links(html, base_url):
    parser = _LinkParser()
    parser.feed(html)
    links = []
    for href, text in parser.links:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        try:
            links.append((urljoin(base_url, href).split("#")[0], text))
        except ValueError:  # one malformed link shouldn't hide the rest of the page
            continue
    return links


JOB_PATH_RE = re.compile(r"/(jobs?|positions?|openings?|vacanc(y|ies)|roles?|careers?)/[^/]+", re.I)
NOT_A_JOB_RE = re.compile(r"/(category|tag|department|team|location|page|blog|news|benefits|culture|life)/|"
                          r"\.(pdf|png|jpe?g|svg)$", re.I)


CAREERS_SEGMENT_RE = re.compile(r"jobs?|positions?|openings?|vacanc(y|ies)|roles?|careers?", re.I)
LANGUAGE_RE = re.compile(r"en|he|iw|fr|de|es|en-us|en-gb|he-il", re.I)  # not "it", "hr" or "qa": those can be jobs
JOB_ID_PARAMS = {"id", "job", "jobid", "job_id", "gh_jid", "jid", "position", "positionid", "position_id", "req",
                 "reqid", "vacancy", "opening", "lever-via", "ashby_jid"}


def _names_after_careers(url):
    """/careers/our-culture/values.html -> ["our-culture", "values"]"""
    parts = [p for p in urlparse(url).path.split("/") if p]
    start = next((i + 1 for i, p in enumerate(parts) if CAREERS_SEGMENT_RE.fullmatch(p)), len(parts))
    return [re.sub(r"\.(html?|php|aspx?)$", "", unquote(p), flags=re.I) for p in parts[start:]]


def is_not_a_job(url):
    """Pages under /careers/ that aren't postings: benefits, culture, "all jobs"...

    Every part after /careers/ must be such a name, so /careers/students/data-intern and /jobs/123/apply still count.
    """
    if JOB_ID_PARAMS & {k.lower() for k in parse_qs(urlparse(url).query)}:
        return False
    names = _names_after_careers(url)
    return bool(names) and all(LANGUAGE_RE.fullmatch(n) or custom_page.is_info_name(n) or custom_page.is_listing_name(n)
                               for n in names)


def _same_site(a, b):
    host = lambda u: urlparse(u).netloc.lower().removeprefix("www.")
    return host(a) == host(b)


def job_links_on_page(html, page_url):
    """Links on a company's own careers page that look like individual job postings."""
    page_path = base_path = urlparse(page_url).path.rstrip("/")
    names = _names_after_careers(page_url)
    if names and custom_page.is_listing_name(names[-1]):
        base_path = page_path.rsplit("/", 1)[0]  # /careers/open-positions lists /careers/<job>
    jobs = {}
    for url, text in page_links(html, page_url):
        path = urlparse(url).path.rstrip("/")
        if (_same_site(url, page_url) and path != page_path and JOB_PATH_RE.search(path)
                and not NOT_A_JOB_RE.search(url) and len(path) > len(base_path) and not is_not_a_job(url)):
            title = text or path.rsplit("/", 1)[-1].replace("-", " ").title()
            jobs.setdefault(url.split("?")[0], _job(url.split("?")[0], title, None, url))
    return list(jobs.values())


def fetch_page(board):
    return job_links_on_page(_request("GET", board["url"]).text, board["url"])


def fetch_custom(board):
    return custom_page.fetch(board)


ATS_NAMES = {
    "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable",
    "recruitee": "Recruitee", "smartrecruiters": "SmartRecruiters", "comeet": "Comeet",
    "workday": "Workday", "page": "Careers page", "custom": "Careers page",
}

FETCHERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
    "workable": fetch_workable,
    "recruitee": fetch_recruitee,
    "smartrecruiters": fetch_smartrecruiters,
    "comeet": fetch_comeet,
    "workday": fetch_workday,
    "page": fetch_page,
    "custom": fetch_custom,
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
    if ats in ("page", "custom"):
        return board["url"]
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


CAREERS_LINK_RE = re.compile(r"career|jobs?\b|join|hiring|open.?(positions|roles)|work.?with.?us|vacanc", re.I)


def _careers_links(html, url):
    """Same-site links on a page that look like they lead to careers / open-positions pages."""
    found = []
    for link, text in page_links(html, url):
        if _same_site(link, url) and link.rstrip("/") != url.rstrip("/") and (
                CAREERS_LINK_RE.search(urlparse(link).path) or CAREERS_LINK_RE.search(text)):
            found.append(link)
    # Try pages like "Open positions" before pages like "Benefits".
    return sorted(dict.fromkeys(found),
                  key=lambda link: any(custom_page.is_info_name(n) for n in _names_after_careers(link)))


def _board_mentioned(html, url):
    """The page names an ATS (e.g. '"source":"ashby"') without linking to it: try the site's domain as the slug."""
    domain = urlparse(url).netloc.lower().removeprefix("www.")
    slugs = list(dict.fromkeys([domain, domain.split(".")[0], domain.replace(".", "")]))
    text = html.lower()
    for ats in PROBE_ORDER:
        if ats not in text:
            continue
        for slug in slugs:
            result = _probe(ats, slug)
            if result and result[1] > 0:
                return result[0]
    return None


def board_from_url(url, depth=1):
    """Resolve a URL: a direct ATS link, or a company page that links/embeds a job board.

    Follows careers-looking links up to `depth` levels (homepage -> careers -> open positions). If no ATS
    is behind it, falls back to watching the job links on the company's own careers page.
    """
    board = board_from_text(url)
    if board:
        return board
    resp = _request("GET", url)
    url, html = resp.url, resp.text
    board = board_from_text(html)
    if board:
        return board
    board = _board_mentioned(html, url)
    if board:
        return board
    if job_links_on_page(html, url):
        return {"ats": "page", "url": url}
    if depth > 0:
        for link in _careers_links(html, url)[:6]:
            try:
                return board_from_url(link, depth - 1)
            except (LookupError, requests.RequestException):
                continue
    raise LookupError(f"no job listings found on {url} (if the page loads jobs with JavaScript, "
                      f"open a job there and send the link of its 'all jobs' page)")


# ---------------------------------------------------------------- detection from a name

PROBE_ORDER = ["greenhouse", "lever", "ashby", "workable", "recruitee"]


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def slug_candidates(name):
    words = re.findall(r"[a-z0-9]+", name.lower())
    tlds = {"com", "io", "ai", "co", "il", "net", "org", "inc", "ltd"}
    core = [w for w in words if w not in tlds] or words
    joined, full = "".join(core), "".join(words)
    dotted = re.sub(r"[^a-z0-9.]", "", name.lower())  # e.g. Ashby's "monday.com"
    candidates = [full, joined, "-".join(core), "_".join(core), dotted]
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
    """Probe the public ATS APIs with guessed board slugs, then fall back to the company's website.

    Returns (board, job_count).
    """
    slugs = slug_candidates(name)
    # Workable/Recruitee rate-limit aggressively, so only try them with the plain name guesses.
    tasks = [(ats, slug) for i, slug in enumerate(slugs) for ats in PROBE_ORDER
             if i < 5 or ats in ("greenhouse", "lever", "ashby")]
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
        trusted = name_matches or slugs.index(slug) < 5
        # Companies often leave a stale, near-empty board behind when they switch ATS: prefer the busy one.
        score = (count > 0, trusted, count, -slugs.index(slug), -PROBE_ORDER.index(ats))
        hits.append((score, board, count))
    hits.sort(key=lambda h: h[0], reverse=True)
    if hits and hits[0][0][:2] == (True, True):  # a trusted board with open jobs
        return hits[0][1], hits[0][2]

    # No convincing ATS board under the company's name: look on the company's own website instead.
    board = detect_by_website(name)
    if board:
        if board["ats"] in ("page", "custom"):
            try:
                found = custom_page.detect(board["url"], _working_board_in)  # may see more than the plain HTML has
                if found[1] or board["ats"] == "custom":
                    return found
            except LookupError:
                if board["ats"] == "custom":
                    raise LookupError(f"found {board['url']} but couldn't read its open positions. "
                                      f"Send the careers page link: /add {name} https://...") from None
        return board, len(fetch_jobs(board))
    if hits:
        return hits[0][1], hits[0][2]
    raise LookupError(f"couldn't find a job board or website for '{name}'. "
                      f"Send the careers page link: /add {name} https://...")


def website_candidates(name):
    """Likely homepages for a company name: 'monday.com' as-is, otherwise immunai.com / .io / .ai / ..."""
    words = re.findall(r"[a-z0-9-]+(?:\.[a-z]{2,})+", name.lower())
    if words:
        return [f"https://{words[0]}", f"https://www.{words[0]}"]
    core = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in {"inc", "ltd"}]
    bases = list(dict.fromkeys(["".join(core), "-".join(core)]))
    return [f"https://{b}.{tld}" for b in bases for tld in ("com", "io", "ai", "co", "co.il", "tech", "dev")]


def detect_by_website(name):
    """Find the company's website, check it's really theirs, and look for its careers page."""
    for site in website_candidates(name):
        try:
            resp = _request("GET", site)
        except requests.RequestException:
            continue
        if _norm(name) not in _norm(resp.text[:300_000]):
            continue  # domain exists but doesn't mention the company: probably not theirs
        for page in [resp.url] + _careers_links(resp.text, resp.url)[:6]:
            try:
                return board_from_url(page, depth=1)
            except (LookupError, requests.RequestException):
                continue
        # No board or plain job links: leave the site's careers page (or its homepage) to the browser.
        careers = [link for link in _careers_links(resp.text, resp.url)
                   if custom_page.words.CAREERS_URL_RE.search(urlparse(link).path)]
        return {"ats": "custom", "url": careers[0] if careers else resp.url}
    return None


def _working_board_in(html):
    """(board, job count) for a job board referenced in the HTML whose API answers, or None."""
    for find in (custom_page.embedded_board, board_from_text):
        try:
            board = find(html)
            if board:
                return board, len(fetch_jobs(board))
        except (LookupError, ValueError, requests.RequestException):
            continue
    return None


def _is_board_link(url):
    return any(regex.search(url) for regex in [WORKDAY_RE, COMEET_RE] + [r for _, r in URL_PATTERNS])


def resolve(name, url=None):
    """Resolve a company to a board. Returns (board, job_count)."""
    if url:
        if _is_board_link(url):
            board = board_from_url(url)  # a job board's own link: its API is exact
            return board, len(fetch_jobs(board))
        simple = None
        try:
            board = board_from_url(url)
            simple = board, len(fetch_jobs(board))
        except (LookupError, ValueError, requests.RequestException) as e:
            print(f"{name}: no job board behind the link ({type(e).__name__}), reading the page in Chrome")
        if simple and simple[1] and simple[0]["ats"] != "page":
            return simple
        # No API to use: read the page like a person would.
        try:
            found = custom_page.detect(url, _working_board_in)
        except LookupError:
            if simple:
                return simple
            raise
        return found if found[1] or not simple else simple
    return detect_by_name(name)
