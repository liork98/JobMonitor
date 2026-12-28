"""Finds the open roles in a page snapshot, whatever the page's structure.

It doesn't look for particular layouts. It finds groups of texts that repeat in the same place of the structure
(every job list is one, whether built from cards, rows, links or plain divs) and scores each group on evidence:
where it links to, Apply controls, locations and job types beside it, the section it's in, and its wording.
No single clue is required, so titles in other languages or without a job word are still found.
The data behind the page (JobPosting markup, JSON the page loaded) is read as well.
"""
import json
import re
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlparse

import page_words as words

NOT_JOB_URL_RE = re.compile(
    r"/(?:benefits?|perks|teams?|departments?|stor(?:y|ies)|bio[\w-]*|board-\d+|people|leadership|news|blog|events?|products?|"
    r"offices|expositions|units|clients|customers|case-studies|press)/", re.I)
NOT_A_NAME_RE = re.compile(
    r"[$€£₪¥]\s?\d|\d[\d,.]*\s?(?:€|zł|kr\b|円|₪|%)|^\W*\d{1,2}[ ./-](?:\d{1,2}|[a-z]{3,9})[ ./-]\d{2,4}|"
    r"^[+()\d\s./-]+$|^\d+(?:[.,]\d+)?\s*(?:hours|hrs|kb|mb|days)\b|\(pdf|©|&copy;|^tel\b", re.I)
ACCEPT = 4.0  # evidence a group needs to count as a job list
CARD_MAX_BLOCKS = 40


def clean(text):
    return " ".join(str(text or "").split())


def same_site(a, b):
    host = lambda url: urlparse(url).netloc.lower().removeprefix("www.")
    return host(a) == host(b)


def could_be_title(text):
    if not 2 <= len(text) <= 130 or len(text.split()) > 18 or not re.search(r"[^\W\d_]", text):
        return False
    if re.search(r"[.!?。！？:：]$", text) and not re.search(r"\b(?:Sr|Jr|Inc|Ltd|etc|[A-Z])\.$", text):
        return False
    if NOT_A_NAME_RE.search(text) and not words.reads_like_role(text):
        return False
    if re.search(r"[\w.+-]+@[\w-]+\.\w|https?://|^[\"“”«„]", text):
        return False
    return not (words.APPLY_RE.search(text) or words.CONTROL_RE.search(text) or words.FIELD_LABEL_RE.search(text)
                or words.OPENINGS_RE.search(text) or words.GENERAL_APPLICATION_RE.search(text)
                or words.LOAD_MORE_RE.search(text) or words.NEXT_RE.search(text) or words.is_info_name(text)
                or words.DESCRIPTION_RE.search(text))


def is_detail(text):
    """A location or job type beside a title: "Tel Aviv · Full-time"."""
    return len(text) <= 90 and bool(words.DETAIL_META_RE.search(text) or words.CJK_META_RE.search(text)
                                    or words.PLACE_RE.search(text))


def is_only_detail(text):
    """All detail and no title: "Remote", "Tel Aviv, Israel"."""
    rest = text
    for regex in (words.DETAIL_META_RE, words.CJK_META_RE, words.PLACE_RE):
        rest = regex.sub("", rest)
    return rest != text and not re.search(r"[^\W\d_]{3,}", rest)


def is_job_link(url, page_url):
    if not url or not url.startswith("http"):
        return False
    parts, here = urlparse(url), urlparse(page_url)
    if parts[:5] == here[:5] and not re.search(r"\d|/.+/", parts.fragment):
        return False  # the page itself
    path = parts.path.rstrip("/")
    if NOT_JOB_URL_RE.search(parts.path):
        return False
    if parts.hostname and words.HIRING_HOST_RE.search(parts.hostname) and (len(path) > 1 or parts.query):
        return not words.is_listing_name(path.rsplit("/", 1)[-1] or "-")
    target = f"{path}?{parts.query}" + (f"/{parts.fragment.strip('/')}" if "/" in parts.fragment else "")
    if not words.JOB_URL_RE.search(target):
        return False
    last = path.rsplit("/", 1)[-1]
    return bool(parts.query) or not (words.is_info_name(last) or words.is_listing_name(last))


# ---------------------------------------------------------------- reading the structure

class _Frame:
    def __init__(self, frame, careers_page=False):
        self.url = frame["url"]
        self.careers_page = careers_page
        self.items = frame["items"]
        self.inside = defaultdict(list)  # element -> blocks within it
        for i, item in enumerate(self.items):
            for element in item["chain"]:
                self.inside[element].append(i)
        self.section = self._sections()

    def _sections(self):
        """For each block: 1 = under "Open positions", -1 = under "Our team", "News"..., 0 = neither."""
        sections, current, level = [], 0, 9
        for item in self.items:
            if not item["zone"]:
                text, heading = item["text"], item["heading"]
                plain = not item["href"] and not item["button"]
                if heading and len(text) <= 90 and words.PAST_ROLES_RE.search(text):
                    current, level = -1, heading
                elif (words.OPENINGS_RE.search(text) or words.NOW_OPEN_RE.search(text)) and (heading or plain):
                    current, level = 1, heading or 6
                elif heading and len(text) <= 90 and words.OTHER_SECTION_RE.search(text) and not (
                        current == 1 and (heading > level and words.reads_like_role(text))):
                    current, level = -1, heading
                elif (heading and len(text) <= 90 and words.OPENINGS_HEADING_RE.search(text)
                      and not words.NO_OPENINGS_RE.search(text)):
                    current, level = 1, heading
                elif (plain and not heading and len(text) <= 160 and words.OPENINGS_INTRO_RE.search(text)
                      and not words.NO_OPENINGS_RE.search(text)):
                    current, level = 1, level if current else 6
                elif heading and current and heading <= level and not words.is_plain_role(text):
                    if heading < level or level < 6:
                        current, level = 0, heading
            sections.append(current)
        return sections

    def card(self, index, rivals):
        """The largest element around a block that holds none of its rivals: its card or row."""
        best = [index]
        for element in reversed(self.items[index]["chain"]):
            blocks = self.inside[element]
            if len(blocks) > CARD_MAX_BLOCKS or any(b in rivals for b in blocks if b != index):
                break
            best = blocks
        if any(b != index for b in best):
            return best
        return self.following(index, rivals)

    def following(self, index, rivals):
        """A flat page has no element around each job: its card is what follows the title, up to the next one."""
        item = self.items[index]
        card = [index]
        for b in range(index + 1, min(index + 14, len(self.items))):
            other = self.items[b]
            if b in rivals or other["zone"] or self.section[b] != self.section[index]:
                break
            if other["heading"] and (not item["heading"] or other["heading"] <= item["heading"]):
                break
            if other["tag"] == item["tag"] and (other["href"] or other["button"] or other["tag"] == "a") and (
                    words.reads_like_role(other["text"])):
                break  # the next title
            card.append(b)
        return card

    def lone_card(self, index):
        """For a block with nothing like it: stop before another title-sized block."""
        me = self.items[index]
        rank = lambda item: (bool(item["heading"]), item["size"])
        best = [index]
        for element in reversed(self.items[index]["chain"]):
            blocks = self.inside[element]
            if len(blocks) > CARD_MAX_BLOCKS or any(
                    b != index and not self.items[b]["zone"] and rank(self.items[b]) >= rank(me)
                    and (self.items[b]["heading"] or words.OPENINGS_RE.search(self.items[b]["text"]))
                    for b in blocks):
                break
            best = blocks
        if any(b != index for b in best):
            return best
        return self.following(index, {index})


class _Candidate:
    def __init__(self, frame, index, card):
        item = frame.items[index]
        self.index, self.card, self.text = index, card, item["text"]
        others = [frame.items[b] for b in card if b != index]
        hrefs = [item["href"]] + [o["href"] for o in others]
        self.job_link = next((h for h in hrefs if is_job_link(h, frame.url)), None)
        applies = [o for o in others if words.APPLY_RE.search(o["text"])]
        for o in others + [item]:
            href = o["href"]
            if href.startswith("mailto:") and "subject=" in href or href.startswith("http") and (
                    words.FORM_HOST_RE.search(urlparse(href).netloc)):
                applies.append(o)  # whatever the button says
        self.apply = bool(applies)
        self.link = (self.job_link or next((o["href"] for o in applies if o["href"].startswith("http")), None)
                     or (item["href"] if item["href"].startswith("http") else None))
        details = [o["text"] for o in others if is_detail(o["text"]) or len(o["text"]) <= 50 and re.search(
            r"(?:^|[^a-z])(?:loc|location|lugar|place|city|ort|standort|lieu|ubicacion|workplace)(?:[^a-z]|$)",
            o["names"].split(" ", 1)[0].lower())]
        self.details = bool(details)
        self.location = next((d for d in details if words.PLACE_RE.search(d) and len(d) <= 60), None)
        self.role = words.reads_like_role(self.text)
        self.section = frame.section[index]
        self.closed = any((o["visible"] or not item["visible"]
                           and not re.search("invisible|hidden", o["names"].split(" ", 1)[0])) and len(o["text"]) <= 40 and words.CLOSED_RE.search(o["text"]) for o in others)
        names = re.sub(r"([a-z])([A-Z])", r"\1-\2", item["names"]).lower()  # jobCard -> job-card
        self.job_class = bool(words.JOB_CLASS_RE.search(names))
        self.other_class = bool(words.NOT_JOB_CLASS_RE.search(names)) and not self.job_class
        self.first = index == min(card)
        self.sub = any(len(o["text"]) <= 140 for o in others)
        self.job_type = any(words.DETAIL_META_RE.search(d) or words.CJK_META_RE.search(d) for d in details)
        self.title_column = bool(item["colhead"] and words.TITLE_HEADER_RE.search(item["colhead"]))
        self.general = any(len(o["text"]) <= 80 and words.GENERAL_APPLICATION_RE.search(o["text"]) for o in others)
        self.elsewhere = any(NOT_JOB_URL_RE.search(urlparse(h).path) for h in hrefs if h.startswith("http"))
        self.plain_link = item["href"] or any(o["href"] for o in others)
        self.portal = any(o["href"] and (words.OPENINGS_RE.search(o["text"]) or words.LOAD_MORE_RE.search(o["text"]))
                          for o in others) and not self.role
        self.listed_only = False
        self.only_a_button = item["button"] and not item["href"] and not others
        self.bullet = (item["tag"] == "li" and not words.is_plain_role(self.text) and not (item["href"] or item["heading"] or item["weight"] >= 600)
                       and not self.job_class and not self.details)
        self.prominent = bool(item["heading"] or item["button"] or item["tag"] == "rowhead" or item["href"] or item["weight"] >= 600 or item["size"] >= 18)
        self.hard = bool(self.job_link or self.apply)
        self.plain_role = bool((item["heading"] > 1 or item["href"] or item["button"])
                               and self.section != -1 and not self.other_class and words.is_plain_role(self.text))

    def score(self):
        score = 3 * bool(self.job_link) + 2.5 * self.apply + 2 * self.role + 1.5 * self.details + 1.5 * self.job_class
        score += 1.5 * self.plain_role
        score += 2.5 * (self.section == 1) + 0.5 * self.prominent + 0.5 * self.first
        score -= 4 * (self.section == -1) + 3 * self.other_class
        score -= 1.5 * (len(self.text.split()) > 11) + 1.5 * self.bullet
        return score


def _group_score(members, careers_page=False):
    share = lambda attribute: sum(bool(getattr(m, attribute)) for m in members) / len(members)
    score = sum(m.score() for m in members) / len(members)
    links = {m.job_link for m in members if m.job_link}
    if links and len(members) > 2 and len(links) == 1:
        score -= 3  # all pointing at one place: cards about something else
    # Repetition alone, or a good section alone, isn't a job list.
    clues = sum([share("job_link") >= .5, share("apply") >= .5, share("role") >= .3, share("details") >= .5,
                 share("job_class") >= .5, all(m.section == 1 for m in members), share("plain_role") >= .6])
    needs = 1 if share("job_link") >= .5 and share("role") >= .3 else 2
    if members[0].section == -1 and share("job_link") < .5:
        return ACCEPT - 1  # people, news, offices: only links to postings make those jobs
    if share("title_column") >= .5:
        return max(score, ACCEPT + 3)
    if clues < needs:
        score = min(score, ACCEPT - 0.1)
    if share("elsewhere") >= .5 or share("other_class") >= .5 or share("only_a_button") >= .5:
        return score
    # Titles can be any words at all: inside a careers context, the repeated list is the job list.
    distinct = len({m.text for m in members}) >= 0.7 * len(members)
    listed = all(m.section == 1 for m in members)
    if score < ACCEPT and len(members) > 1 and distinct:
        for member in members:
            member.listed_only = share("job_type") < .5 and share("hard") < .5
        if listed and max(share("sub"), share("prominent"), share("plain_link")) >= .6:
            return max(score, ACCEPT + 0.2)
        if careers_page and all(m.section != -1 for m in members) and max(share("sub"), share("prominent")) >= .6 and (
                share("role") >= .5 or share("apply") >= .5 or share("job_type") >= .5 or share("job_link") >= .8):
            return max(score, ACCEPT + 0.1)
    elif listed and members[0].prominent and members[0].first and members[0].sub and (
            members[0].job_type or members[0].hard):
        return max(score, ACCEPT + 0.1)
    return score


def roles_in_structure(frame_data, careers_page=False):
    """[(title, link, location)] found from the page's structure."""
    frame = _Frame(frame_data, careers_page)
    h1s = sum(item["heading"] == 1 and not item["zone"] for item in frame.items)
    groups = defaultdict(list)
    for i, item in enumerate(frame.items):
        if item["zone"] or item["form"] or item["struck"] or item["tag"] == "th" or not could_be_title(item["text"]):
            continue
        if is_only_detail(item["text"]) or item["ishead"] or item["heading"] == 1 and h1s == 1:
            continue
        if item["colhead"] and words.OTHER_HEADER_RE.search(item["colhead"]):
            continue
        if words.CLOSED_RE.search(item["text"]):
            continue
        groups[(item["sig"], frame.section[i])].append(i)

    scored = []
    for indexes in groups.values():
        rivals = set(indexes)
        members = [_Candidate(frame, i, frame.card(i, rivals) if len(indexes) > 1 else frame.lone_card(i))
                   for i in indexes]
        members = [m for m in members if not m.closed and not m.portal and not (m.general and not m.role and not m.first)]
        if not members:
            continue
        score = _group_score(members, careers_page)
        if score >= ACCEPT:
            # In a group that mixes jobs with other cards of the same style, keep those with evidence of their own.
            if sum(m.hard for m in members) >= len(members) / 2:
                members = [m for m in members if m.hard or m.role]
            elif sum(m.role for m in members) and any(m.section != 1 for m in members):
                members = [m for m in members if m.role or m.hard or m.details]
            scored.append((score, members))
        elif len(members) > 1:
            # A group that isn't a list as a whole can still hold a job or two with clear evidence.
            for member in members:
                if member.hard and member.role and member.score() >= ACCEPT + 1:
                    scored.append((member.score(), [member]))

    # Being repeated in the right place is only good enough when no list with real evidence is beside it.
    if any(not ms[0].listed_only and len(ms) > 1 and sum(m.hard for m in ms) >= len(ms) / 2 for _, ms in scored):
        scored = [(score, ms) for score, ms in scored if not ms[0].listed_only]

    # A card has one title. Where groups overlap (title, department, location), the most title-like one wins.
    def title_likeness(entry):
        score, members = entry
        items = [frame.items[m.index] for m in members]
        average = lambda values: sum(values) / len(members)
        return (score + 2 * average([m.role for m in members]) + average([m.first for m in members])
                + average([bool(i["heading"]) for i in items]) + average([i["size"] for i in items]) / 16
                + average([i["weight"] >= 600 for i in items]) * 0.5
                - 2 * average([is_detail(m.text) and not m.role for m in members])
                - 1.5 * (len(members) > 2 and len({m.text for m in members}) <= len(members) / 2))

    # Headers of departments or cities contain several titles of a more specific group: they aren't titles.
    headers = set()
    strength = lambda members: sum(m.role + m.hard for m in members) / len(members)
    for a, (_, outer) in enumerate(scored):
        for b, (_, inner) in enumerate(scored):
            if a != b and len(inner) > len(outer) and strength(inner) >= strength(outer):
                inner_indexes = {m.index for m in inner}
                if any(len(inner_indexes & set(m.card)) > 1 and m.index == min(m.card) for m in outer):
                    headers.add(a)
    ranked = sorted((entry for n, entry in enumerate(scored) if n not in headers), key=title_likeness, reverse=True)

    chosen, taken, titles = [], set(), set()
    for _, members in ranked:
        free = [m for m in members if m.index not in taken and not titles.intersection(m.card)]
        for member in free:
            chosen.append(member)
            titles.add(member.index)
            taken.update(member.card)
    chosen.sort(key=lambda m: m.index)
    return [(m.text, m.link, m.location) for m in chosen]


# ---------------------------------------------------------------- reading the data

TITLE_KEYS = ("title", "jobtitle", "job_title", "positionname", "position_name", "postingtitle", "posting_title",
              "jobname", "job_name", "jobopeningname", "requisitiontitle", "name", "text", "position", "role")
LINK_KEYS = ("url", "joburl", "job_url", "absolute_url", "hostedurl", "applyurl", "apply_url", "careers_url",
             "canonicalpositionurl", "externalpath", "link", "href", "permalink", "path")
JOB_KEY_RE = re.compile(
    r"^(?:job|position|posting|requisition|req_?id|vacancy|opening)|apply|employment|workplace|department|"
    r"jobtitle|hiring|closingdate|primarylocation", re.I)
PLACE_KEY_RE = re.compile(r"location|city|country|office|remote|region", re.I)
JOB_LIST_RE = re.compile(
    r"job|position|posting|requisition|vacanc|opening|opportunit|career|recruit|stellen|offres|vagas|vacature", re.I)
NOT_JOB_LIST_RE = re.compile(
    r"testimonial|employee|member|author|product|article|blog|news|event(?!ually)|benefit|perk|menu|navigation|track|"
    r"analytics|datalayer|category|categories|departments$|locations$|offices$|filters?|facets?|leader|team$", re.I)


def _value_text(value):
    if isinstance(value, str):
        return clean(re.sub(r"<[^>]+>", "", value))
    if isinstance(value, dict):
        for key in ("rendered", "text", "name", "label", "value", "en", "city", "addressLocality"):
            if isinstance(value.get(key), str):
                return clean(value[key])
    if isinstance(value, list) and value:
        return _value_text(value[0])
    return ""


def _walk(node, name="", depth=0):
    """Every list of objects in some JSON, with the key it was under."""
    if depth > 25:
        return
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, f"{name}.{key}"[-120:], depth + 1)
    elif isinstance(node, list):
        records = [n for n in node if isinstance(n, dict)]
        if records:
            yield name, records
        for value in node:
            if isinstance(value, (dict, list)):
                yield from _walk(value, name, depth + 1)


def roles_in_data(source_url, data):
    """[(title, link, location)] lists in JSON that look like job lists."""
    lists = []
    for name, records in _walk(data):
        if NOT_JOB_LIST_RE.search(name.rsplit(".", 1)[-1]):
            continue
        keys = Counter(key for record in records for key in record)
        common = [key for key, count in keys.items() if count >= len(records) / 2]
        lower = {key.lower(): key for key in common}
        title_key = next((lower[k] for k in TITLE_KEYS if k in lower
                          and any(_value_text(r.get(lower[k])) for r in records)), None)
        if not title_key:
            continue
        job_keys = sum(bool(JOB_KEY_RE.search(key)) for key in common)
        places = any(PLACE_KEY_RE.search(key) for key in common)
        named = bool(JOB_LIST_RE.search(f"{urlparse(source_url).path} {name}")
                     or words.HIRING_HOST_RE.search(urlparse(source_url).hostname or ""))
        titles = [_value_text(record.get(title_key)) for record in records]
        roles = sum(map(words.reads_like_role, titles)) / len(titles)
        if job_keys + places + 2 * named + (roles >= .4) < 3 or not (job_keys or places) or not (named or roles >= .4):
            continue
        link_key = next((lower[k] for k in LINK_KEYS if k in lower), None)
        place_key = next((key for key in common if PLACE_KEY_RE.search(key)), None)
        found = []
        for record, title in zip(records, titles):
            status = str(record.get("status", record.get("state", ""))).lower()
            if status in ("closed", "draft", "archived", "inactive", "expired", "filled", "internal"):
                continue
            if record.get("active") is False or record.get("isActive") is False or record.get("published") is False:
                continue
            if not could_be_title(title):
                continue
            link = _value_text(record.get(link_key)) if link_key else ""
            try:
                link = urljoin(source_url, link) if link else None
            except ValueError:
                link = None
            found.append((title, link, _value_text(record.get(place_key)) or None if place_key else None))
        if found:
            lists.append(found)
    return lists


def roles_in_json_ld(blocks, page_url):
    found = []

    def walk(node, depth=0):
        if depth > 25:
            return
        if isinstance(node, list):
            for child in node:
                walk(child, depth + 1)
        elif isinstance(node, dict):
            if "JobPosting" in str(node.get("@type", "")):
                title = _value_text(node.get("title") or node.get("name"))
                if not title or words.GENERAL_APPLICATION_RE.search(title):
                    return
                place = node.get("jobLocation")
                place = place[0] if isinstance(place, list) and place else place
                address = place.get("address") if isinstance(place, dict) else None
                link = node.get("url")
                found.append((title, urljoin(page_url, link) if isinstance(link, str) else None,
                              _value_text(address) or None))
            else:
                for child in node.values():
                    walk(child, depth + 1)

    for block in blocks:
        try:
            walk(json.loads(block, strict=False))
        except ValueError:
            continue
    return found


def _loads(text):
    try:
        return json.loads(text)
    except ValueError:
        return None


def looks_like_careers_page(snapshot):
    parts = urlparse(snapshot.url)
    if (parts.hostname or "").startswith(("careers.", "jobs.", "career.", "karriere.")):
        return True
    if words.CAREERS_URL_RE.search(parts.path + parts.fragment):
        return True
    return any(words.CAREERS_RE.search(frame["title"]) or any(
        item["heading"] in (1, 2) and not item["zone"] and words.CAREERS_RE.search(item["text"])
        for item in frame["items"]) for frame in snapshot.frames)


def roles_in_snapshot(snapshot):
    """[(title, link, location)] from everything known about one state of a page."""
    shown, declared, lists = [], [], []
    careers_page = looks_like_careers_page(snapshot)
    for frame in snapshot.frames:
        shown += roles_in_structure(frame, careers_page)
        declared += roles_in_json_ld(frame["ld"], frame["url"])
        for text in frame["data"] + frame["state"]:
            lists += roles_in_data(frame["url"], _loads(text))
    for url, data in snapshot.responses:
        lists += roles_in_data(url, data)

    key = lambda title: clean(title).lower()
    visible = [i["text"].lower() for f in snapshot.frames for i in f["items"] if not i["zone"]]
    all_text = "\n".join(visible)
    if declared:
        # JobPosting markup is exact, but some sites only mark up part of the list.
        marked, seen = {key(t) for t, _, _ in declared}, {key(t) for t, _, _ in shown}
        if marked & seen and seen - marked:
            return shown + [d for d in declared if key(d[0]) not in seen]
        return declared
    if not lists:
        return shown
    seen = {key(t) for t, _, _ in shown}
    on_page = lambda found: sum(key(t) in all_text for t, _, _ in found)
    data = max(lists, key=lambda found: (len(seen & {key(t) for t, _, _ in found}), on_page(found), len(found)))
    in_data = {key(t) for t, _, _ in data}
    if not seen:
        return data
    if len(seen & in_data) >= 0.8 * len(seen):
        return data  # the same list, complete (the page may show only some of it)
    if on_page(data) == len(data) and len(data) > len(seen & in_data):
        # Every item of the data is on the page, so it's the real list, and `shown` picked up something else too.
        return data if len(seen & in_data) >= 0.5 * len(seen) else shown + [d for d in data if key(d[0]) not in seen]
    return shown
