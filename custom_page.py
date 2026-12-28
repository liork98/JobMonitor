"""Careers pages of any structure, for companies without a job board the app has an API for.

    page_browser.py   opens the page in headless Chrome and reveals what's on it
    page_reader.py    finds the roles in it
    page_words.py     words careers pages use, in many languages

This module decides which pages to read (following "See open roles" links, pagination and other hiring platforms)
and turns what was found into jobs. When no role can be recognized, a fingerprint of the page's text lets main.py
report that the page changed, so nothing is missed silently.
"""
import hashlib
import re
from urllib.parse import urlparse

import page_browser
import page_reader
import page_words as words
from page_words import is_info_name, is_listing_name  # noqa: F401 - ats.py uses them from here

READER_VERSION = 3  # raise when roles are recognized differently: main.py then re-records roles silently
TIME_BUDGET = 60  # seconds for one company
MAX_PAGES = 12  # listing pages followed for one company
MAX_DEPTH = 2  # clicks from the link that was given to the list of roles

COMEET_UID_RE = re.compile(r"""company[-_]uid["']?\s*[:=]\s*["']([0-9A-Fa-f]{2}\.[0-9A-Fa-f]{3})["']""")
COMEET_TOKEN_RE = re.compile(r"""\btoken["']?\s*[:=]\s*["']([A-Za-z0-9]{16,})["']""")
GREENHOUSE_EMBED_RE = re.compile(r"greenhouse\.io/embed/job_board(?:/js)?\?for=([A-Za-z0-9_-]+)")


def embedded_board(html):
    """Job-board widgets that are configured in a script, so there's no board link to find."""
    m = GREENHOUSE_EMBED_RE.search(html)
    if m:
        return {"ats": "greenhouse", "id": m.group(1)}
    uid, token = COMEET_UID_RE.search(html), COMEET_TOKEN_RE.search(html)
    if uid and token:
        return {"ats": "comeet", "uid": uid.group(1).upper(), "token": token.group(1)}
    return None


class Roles(list):
    """A job list that also carries what main.py needs to watch the page."""

    def __init__(self, jobs, fingerprint, says_no_openings, html="", is_careers=True):
        super().__init__(jobs)
        self.fingerprint, self.says_no_openings = fingerprint, says_no_openings
        self.html, self.is_careers = html, is_careers


def _problem(snapshot):
    """Why a page can't be read at all, or None."""
    if snapshot.status in (401, 403):
        return f"the site answered HTTP {snapshot.status} (the website blocks automated visitors)"
    if snapshot.status >= 400:
        return f"the site answered HTTP {snapshot.status}"
    main = next((f for f in snapshot.frames if f["main"]), None)
    if not main:
        return "the page didn't load"
    text = " ".join(i["text"] for i in main["items"])
    if words.BLOCKED_RE.search(main["title"]) or len(text) < 700 and words.BLOCKED_RE.search(text):
        return "the website blocks automated visitors"
    headings = [i["text"] for i in main["items"] if i["heading"] == 1]
    if any(words.MISSING_RE.search(t) for t in [main["title"]] + headings):
        return "the link leads to a 'page not found' page"
    return None


def _main_text(snapshots):
    return [i["text"] for s in snapshots[:1] for f in s.frames for i in f["items"] if not i["zone"]]


def _is_careers(url, snapshots):
    parts = urlparse(url)
    if (parts.hostname or "").startswith(("careers.", "jobs.", "career.", "karriere.")):
        return True
    if words.HIRING_HOST_RE.search(parts.hostname or "") or words.CAREERS_URL_RE.search(parts.path + parts.fragment):
        return True
    for frame in snapshots[0].frames:
        if words.CAREERS_RE.search(frame["title"]):
            return True
        if any(i["heading"] and not i["zone"] and words.CAREERS_RE.search(i["text"]) for i in frame["items"]):
            return True
        if not frame["main"] and words.HIRING_HOST_RE.search(urlparse(frame["url"]).hostname or ""):
            return True
    return False


def _same_company(a, b):
    """careers.acme.com and www.acme.com."""
    base = lambda url: ".".join((urlparse(url).hostname or "").split(".")[-2:])
    return base(a) == base(b) and base(a) not in ("co.il", "co.uk", "com.au", "co.jp", "com.br", "github.io")


def _links_to_lists(snapshots, role_links):
    """Links likely to lead to the list of roles, best first: [(score, url)]."""
    scores = {}
    for snapshot in snapshots:
        for frame in snapshot.frames:
            here = frame["url"].split("#")[0]
            for item in frame["items"]:
                url, text = item["href"], item["text"]
                if not url.startswith("http") or url in role_links or url.rstrip("/") == frame["url"].rstrip("/"):
                    continue
                parts = urlparse(url)
                if url.split("#")[0] == here and "/" not in parts.fragment:
                    continue  # further down the same page
                if re.search(r"\.(?:pdf|docx?|zip|png|jpe?g)$", parts.path, re.I) or words.APPLY_RE.search(text):
                    continue
                hiring_platform = bool(words.HIRING_HOST_RE.search(parts.hostname or ""))
                own_site = page_reader.same_site(url, frame["url"]) or _same_company(url, frame["url"])
                last = parts.path.rstrip("/").rsplit("/", 1)[-1]
                score = 0
                if words.OPENINGS_RE.search(text) or words.LOAD_MORE_RE.search(text) and words.CAREERS_RE.search(text):
                    score = 5
                elif hiring_platform and parts.path.count("/") <= 3:
                    score = 4
                elif own_site and last and is_listing_name(last) and last.lower() not in ("index", "all", "search"):
                    score = 4 if not item["zone"] else 2
                elif own_site and len(text) <= 40 and words.CAREERS_RE.search(text) and not is_info_name(text):
                    score = 3 if not item["zone"] else 2
                elif own_site and parts.path and words.CAREERS_URL_RE.search(last) and len(last) <= 20:
                    score = 1
                if score and is_info_name(last):
                    score -= 2
                if score > scores.get(url, 0):
                    scores[url] = score
            if not frame["main"] and words.HIRING_HOST_RE.search(urlparse(frame["url"]).hostname or ""):
                scores.setdefault(frame["url"], 2)
    return sorted(((score, url) for url, score in scores.items()), key=lambda s: -s[0])


def _to_jobs(found_lists, page_url):
    """Merge what each page and each state of a page showed into jobs with stable IDs.

    IDs are the titles (numbered when a title repeats), so they survive tracking parameters, re-ordering and redesigns.
    """
    merged = {}  # lower-case title -> {link: (title, link, location)}
    for found in found_lists:
        here = {}
        for title, link, location in found:
            title = page_reader.clean(title)
            link = link if link and link.startswith(("http://", "https://")) else None
            here.setdefault(title.lower(), {}).setdefault(link, (title, link, location))
        for title_key, by_link in here.items():
            if len(by_link) > 1:
                by_link.pop(None, None)  # the same role, shown a second time without its link
            best = merged.setdefault(title_key, {})
            for link, role in by_link.items():
                if link and None in best:
                    best.pop(None)
                if link or not best:
                    best.setdefault(link, role)
    jobs = []
    for title_key, by_link in merged.items():
        for n, (title, link, location) in enumerate(by_link.values()):
            jobs.append({"id": f"{title_key}#{n + 1}" if n else title_key, "title": title,
                         "location": location or "N/A", "url": link or page_url})
    return jobs


def read(url):
    """Open a careers link like a person would and return its Roles. Raises LookupError if it can't be read."""
    try:
        with page_browser.Visit(TIME_BUDGET) as visit:
            return _read(visit, url)
    except page_browser.BrowserError as e:
        raise LookupError(str(e)) from None


def _read(visit, url):
    snapshots = visit.load(url)
    problem = _problem(snapshots[0])
    if problem:
        raise LookupError(problem)
    first = snapshots
    found_lists, html, texts = [], [], _main_text(first)
    is_careers = _is_careers(first[0].url, first)
    says_none = bool(words.NO_OPENINGS_RE.search("\n".join(texts)))
    queue, visited, pages = [], {url.rstrip("/"), first[0].url.rstrip("/")}, 1

    def study(snapshots, depth):
        links = set()
        found_here = False
        for snapshot in snapshots:
            found = page_reader.roles_in_snapshot(snapshot)
            found_lists.append(found)
            found_here = found_here or bool(found)
            links.update(link for _, link, _ in found if link)
            html.append(snapshot.html)
        for next_page in snapshots[0].next_pages:
            queue.append((10, depth, next_page))  # more of the same list
        if depth < MAX_DEPTH:
            # With roles already found, only follow a clear "all openings" link: the list here may be partial.
            need = 5 if found_here else 1
            queue.extend((score, depth + 1, link) for score, link in _links_to_lists(snapshots, links)[:5] if score >= need)
        queue.sort(key=lambda entry: -entry[0])
        return found_here

    found_any = study(first, 0)
    unproductive = 0
    while queue and pages < MAX_PAGES and visit.time_left() > 6:
        score, depth, link = queue.pop(0)
        if link.rstrip("/") in visited or found_any and score < 5 or unproductive >= 6:
            continue
        visited.add(link.rstrip("/"))
        pages += 1
        try:
            snapshots = visit.load(link)
        except page_browser.BrowserError:
            continue  # a broken link doesn't make the page itself untrackable
        if _problem(snapshots[0]):
            continue
        text = _main_text(snapshots)
        texts += text
        says_none = says_none or bool(words.NO_OPENINGS_RE.search("\n".join(text)))
        is_careers = is_careers or score >= 3 and _is_careers(snapshots[0].url, snapshots)
        if study(snapshots, depth):
            found_any = True
        else:
            unproductive += 1

    jobs = _to_jobs(found_lists, url)
    if not jobs and not says_none:
        main = next(f for f in first[0].frames if f["main"])
        if main["password"]:
            raise LookupError("the page needs a login")
        if main["scripts"] and len(" ".join(texts)) < 20:
            raise LookupError("the page is built with JavaScript and showed no content")
    # Sorted and without numbers, so counters, dates and re-ordered banners don't count as changes.
    lines = sorted({re.sub(r"\d+", "", line).strip() for line in texts})
    fingerprint = hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]
    return Roles(jobs, fingerprint, says_none, "\n".join(html), bool(is_careers or says_none or jobs))


_just_read = {}  # url -> Roles: setting a company up and its first check are one look at the page


def fetch(board):
    roles = _just_read.pop(board["url"], None)
    if roles is None:
        roles = read(board["url"])
    return roles


def detect(url, board_in_html):
    """(board, job count) for a careers link of any structure.

    `board_in_html(html)` finds a job board that the rendered page uses: its API beats reading the page.
    """
    roles = read(url)
    found = board_in_html(roles.html)
    if found:
        board, count = found
        if count and count >= len(roles):
            if board["ats"] == "comeet":
                board.setdefault("page", url)  # where to point people: the widget has no page of its own
            return board, count
    if not roles.is_careers:
        raise LookupError("it doesn't look like a careers page")
    _just_read[url] = roles
    return {"ats": "custom", "url": url}, len(roles)
