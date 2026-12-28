"""Opens careers pages in headless Chrome and takes snapshots of what is on them, for page_reader.py.

A real browser is what makes any structure readable: content built with JavaScript, iframes, shadow DOM,
"Load more" buttons, pagination, tabs, infinite scroll, and the data the page loads behind the scenes.
"""
import atexit
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import page_words as words

NAVIGATION_TIMEOUT = 20  # seconds
SETTLE_MAX = 8  # seconds to wait for a page to stop changing
QUIET = 0.8  # seconds without changes or pending requests that count as "finished loading"
MAX_CLICKS = 25  # "Load more", pages and tabs clicked on one page
MAX_RESPONSE = 5_000_000  # bytes of JSON worth keeping


class BrowserError(RuntimeError):
    pass


# Runs inside every frame. Returns the page as a list of text blocks, each with where it sits in the structure.
COLLECT_JS = r"""
() => {
  const SKIP = new Set(['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','SVG','svg','HEAD','OPTION','SELECT','TEXTAREA','IFRAME','CANVAS','VIDEO']);
  const META_CLASS = /(?:^|[^a-z])(?:loc|location|city|meta|dept|department|team|tag|badge|type|category|date|icon|arrow|count|subtitle)(?:[^a-z]|$)/i;
  const STATE_CLASS = /^(?:active|open|opened|closed|show|shown|hide|hidden|visible|current|selected|expanded|collapsed|collapse|odd|even|first|last|is-.*|aos-.*|animate.*|wow|fade.*|in|post-\d+|item-\d+|elementor-element-[0-9a-f]+|elementor-repeater-item-.*|comp-.*|framer-[0-9a-z]{5,}-container|.*\d{3,}.*)$/i;
  const items = [], ids = new Map();
  const idOf = el => { if (!ids.has(el)) ids.set(el, ids.size + 1); return ids.get(el); };
  const parentOf = el => el.assignedSlot || el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
  const classOf = el => (el.getAttribute && el.getAttribute('class')) || '';

  // "<strong>Title</strong> <span>Paris</span>": neighbours of different kinds are separate pieces of text
  const separate = el => {
    if (/^H[1-6]$/.test(el.tagName) || el.closest('h1,h2,h3,h4,h5,h6')) return false;
    const kinds = [];
    for (const c of el.childNodes) {
      if (c.nodeType === 3 && /[^\s|·•,–—-]/.test(c.textContent)) return false;
      if (c.nodeType === 1 && !SKIP.has(c.tagName) && c.textContent.trim().length > 1) kinds.push(c.tagName + '.' + classOf(c));
    }
    if (kinds.length < 2) return false;
    if (new Set(kinds).size > 1 || /^(A|LI|TR|BUTTON|SUMMARY)$/.test(el.tagName)) return true;
    // a row among rows shaped the same
    return !!el.parentElement && el.children.length < 6 && [...el.parentElement.children].filter(
      c => c !== el && c.tagName === el.tagName && c.children.length === el.children.length && classOf(c) === classOf(el)).length > 0;
  };

  // "<p><b>Title</b> Paris</p>", row after row
  const boldTitle = el => {
    if (/^H[1-6]$/.test(el.tagName) || el.closest('h1,h2,h3,h4,h5,h6') || !el.parentElement) return false;
    const nodes = [...el.childNodes].filter(c => c.textContent.trim());
    if (nodes.length < 2 || nodes[0].nodeType !== 1 || !/^(B|STRONG)$/.test(nodes[0].tagName)) return false;
    if (nodes[0].textContent.trim().length < 2 || el.textContent.length > 160) return false;
    return [...el.parentElement.children].filter(c => c.tagName === el.tagName && classOf(c) === classOf(el)).length > 1;
  };

  // Which column of a repeated row this is, so that a title, a team and a city don't look like the same thing
  const column = el => {
    for (let node = el, i = 0; node && i < 4; node = node.parentElement, i++) {
      const row = node.parentElement;
      if (!row || /^(BODY|MAIN|HTML)$/.test(row.tagName) || row.children.length > 9) continue;
      if (/^(TD|TH)$/.test(node.tagName) || /cell/.test(node.getAttribute('role') || '')) return ':' + [...row.children].indexOf(node);
      // only a piece of a row: something that holds more than this text is a row or card of its own
      if (/^(LI|ARTICLE|TR|SECTION|DETAILS)$/.test(node.tagName) || node.textContent.trim() !== el.textContent.trim()) return '';
      if (node.tagName === 'A' && node.href && !/^(LI|TR)$/.test(row.tagName)) return '';
      const kind = c => c.tagName + classOf(c).replace(/\d+/g, '#');
      const alike = [...row.children].filter(c => kind(c) === kind(node));
      if (alike.length < 2 || !row.parentElement) continue;
      if (/^(A|LI|TR|DT)$/.test(row.tagName) || classOf(row) &&
          [...row.parentElement.children].filter(c => kind(c) === kind(row)).length > 1 &&
          !node.querySelector('h1,h2,h3,h4,h5,h6') && !/^H[1-6]$/.test(node.tagName))
        return ':' + alike.indexOf(node);
    }
    return '';
  };

  // The header above a table or grid cell
  const headerOf = el => {
    const cell = el.closest('td,th,[role=gridcell],[role=cell]');
    const row = cell && cell.parentElement, table = cell && cell.closest('table,[role=grid],[role=table]');
    if (!row || !table) return '';
    const head = [...table.querySelectorAll('tr,[role=row]')].find(r => r.children.length > 1 &&
      [...r.children].every(c => c.tagName === 'TH' || c.getAttribute('role') === 'columnheader'));
    if (!head || head === row || head.children.length !== row.children.length) return '';
    return head.children[[...row.children].indexOf(cell)].textContent.trim().slice(0, 60);
  };

  const isInline = el => {
    const tag = el.tagName;
    if (/^(A|BUTTON|BR|LI|TD|TH|SUMMARY|LABEL)$/.test(tag) || /^H[1-6]$/.test(tag)) return false;
    if (el.shadowRoot || META_CLASS.test(classOf(el))) return false;
    for (const child of el.children) if (!isInline(child)) return false;
    const display = getComputedStyle(el).display;
    if (display === 'inline' || display === 'contents') return true;
    // letters or words split up for animations
    return display === 'inline-block' && el.textContent.trim().length < 3;
  };

  const emit = (el, text) => {
    text = text.replace(/[\u200b\u200e\u200f\u00ad\ufeff]/g, '').replace(/\s+/g, ' ').trim()
      .replace(/^[\u25a0\u25a1\u25cf\u25cb\u25c6\u25c7\u25b6\u25b8\u25ba\u25aa\u25fe\u2022\u2713\u2714+]+\s+/, '');
    if (!text || text.length > 3000 || items.length >= 20000) return;
    const chain = [];
    for (let node = el; node && chain.length < 80; node = parentOf(node)) chain.push(node);
    let zone = '', href = '', heading = 0, button = false, inMain = false, inHeader = false, inForm = false;
    for (const node of chain) {
      const tag = node.tagName, role = node.getAttribute('role') || '';
      if (tag === 'NAV' || role === 'navigation' || role === 'menubar') zone = zone || 'nav';
      if ((tag === 'UL' || tag === 'OL') && /(?:^|[^a-z])(?:menu|mega|navbar|nav)(?:[^a-z]|$)/i.test(classOf(node) + ' ' + (node.id || ''))) zone = zone || 'nav';
      if (tag === 'FIELDSET' || tag === 'LABEL') zone = zone || 'filter';
      if (tag === 'FOOTER' && !chain.some(n => n.tagName === 'ARTICLE' || n.tagName === 'LI') || role === 'contentinfo') zone = zone || 'footer';
      if (tag === 'MAIN' || tag === 'ARTICLE' || role === 'main' || tag === 'LI' && !inHeader) inMain = true;
      if (tag === 'HEADER' && !inMain) inHeader = true;
      if (tag === 'FORM') inForm = !!node.querySelector('input[type=email],input[type=file],input[type=password],textarea');
      if (tag !== 'BODY' && tag !== 'HTML' && /cookie|consent|onetrust|cybot|gdpr/i.test((node.id || '') + ' ' + classOf(node))
          && node.textContent.length < 5000) zone = zone || 'cookie';
      if (!href) {
        if (node.href && typeof node.href === 'string' && tag === 'A') href = node.href;
        else {
          const data = node.getAttribute('data-href') || node.getAttribute('data-url') || node.getAttribute('data-link') ||
            ((node.getAttribute('onclick') || '').match(/location(?:\.href)?\s*=\s*['"]([^'"]+)/) || [])[1];
          if (data && tag !== 'BODY' && tag !== 'HTML') try { href = new URL(data, document.baseURI).href; } catch (e) {}
        }
      }
      if (!heading) {
        if (/^H[1-6]$/.test(tag)) heading = +tag[1];
        else if (role === 'heading') heading = +(node.getAttribute('aria-level') || 3);
      }
      if (tag === 'BUTTON' || tag === 'SUMMARY' || !href && node.getAttribute('tabindex') === '0' || role === 'button' || role === 'tab') button = true;
    }
    if (!zone && inHeader && !chain.some(n => n.tagName === 'MAIN' || n.tagName === 'ARTICLE')) zone = 'header';
    const style = getComputedStyle(el);
    let visible = true;
    try { visible = el.checkVisibility({visibilityProperty: true}); } catch (e) {}
    items.push({
      text, href, heading, button, zone, visible, form: inForm,
      tag: el.tagName === 'TH' && [...el.parentElement.children].some(c => c.tagName === 'TD') ? 'rowhead' : el.tagName.toLowerCase(),
      colhead: headerOf(el),
      ishead: !!el.closest('[role=columnheader]') || !!el.closest('caption'),
      struck: !!el.closest('s, del, strike') || /line-through/.test(style.textDecorationLine || ''),
      size: parseFloat(style.fontSize) || 16,
      weight: parseInt(style.fontWeight) || 400,
      chain: chain.map(idOf).reverse(),
      sig: chain.slice(0, 7).map(n => n.tagName.toLowerCase() +
        classOf(n).split(/\s+/).filter(c => c && !STATE_CLASS.test(c)).sort().map(c => '.' + c.replace(/\d+/g, '#')).join('')).join('<') + column(el),
      names: chain.slice(0, 6).filter(n => n.tagName !== 'BODY' && n.tagName !== 'HTML').map(n => classOf(n) + ' ' + (n.id || '')).join(' '),
    });
  };

  const walk = el => {
    if (SKIP.has(el.tagName)) return;
    let text = '', owner = el;
    const flush = () => { emit(owner, text); text = ''; owner = el; };
    const apart = separate(el) || boldTitle(el);
    const children = el.shadowRoot ? el.shadowRoot.childNodes
      : el.tagName === 'SLOT' && el.assignedNodes().length ? el.assignedNodes() : el.childNodes;
    for (const child of children) {
      if (child.nodeType === 3) {
        if (child.textContent.trim() && text.trim() && owner !== el) owner = el;
        text += child.textContent;
      } else if (child.nodeType === 1) {
        if (SKIP.has(child.tagName)) continue;
        if (!apart && isInline(child) && !separate(child)) {
          if (!text.trim()) owner = child; else owner = el;
          text += child.textContent;
        } else { flush(); walk(child); }
      }
    }
    flush();
  };
  if (document.body) walk(document.body);

  return {
    items,
    title: document.title || '',
    scripts: document.scripts.length,
    password: [...document.querySelectorAll('input[type=password]')].some(e => e.offsetParent !== null),
    ld: [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent).slice(0, 300),
    data: [...document.querySelectorAll('script[type="application/json"],script#__NEXT_DATA__,script#__NUXT_DATA__')]
      .map(s => s.textContent).filter(t => t.length < 5e6).slice(0, 30),
    state: ['__NUXT__', '__INITIAL_STATE__', '__PRELOADED_STATE__', '__APP_STATE__', '__remixContext', 'phApp'].map(k => {
      try { const s = window[k] && JSON.stringify(window[k]); return s && s.length < 5e6 ? s : null; } catch (e) { return null; }
    }).filter(Boolean),
  };
}
"""

# Finds controls that reveal more jobs, and marks the one to click.
CONTROLS_JS = r"""
() => {
  const out = [];
  const visit = root => {
    for (const el of root.querySelectorAll('*')) {
      if (el.shadowRoot) visit(el.shadowRoot);
      const tag = el.tagName, role = el.getAttribute('role') || '', cls = el.getAttribute('class') || '';
      const pointer = /^(BUTTON|A|SUMMARY)$/.test(tag) || /^(button|tab|link)$/.test(role) || el.hasAttribute('onclick') ||
        (/^(DIV|SPAN|LI|P)$/.test(tag) && el.children.length < 3 && el.textContent.length < 60 && getComputedStyle(el).cursor === 'pointer');
      if (!pointer || out.length >= 1500) continue;
      if (el.closest('footer, form:has(input[type=email]), form:has(input[type=file]), form:has(input[type=password])')) continue;
      const label = (el.getAttribute('aria-label') || '') + '|' + (el.getAttribute('rel') || '');
      let around = '';
      for (let n = el.parentElement, i = 0; n && i < 4; n = n.parentElement, i++) around += ' ' + (n.getAttribute('class') || '') + ' ' + (n.id || '');
      let visible = true;
      try { visible = el.checkVisibility({visibilityProperty: true}); } catch (e) {}
      if (!el.__jm) el.__jm = String(Math.random()).slice(2);
      out.push({
        key: el.__jm, text: (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 90), label, cls, around,
        href: tag === 'A' ? (el.getAttribute('href') || '') : '', url: tag === 'A' ? (el.href || '') : '',
        digits: /^\d{1,2}$/.test(el.textContent.trim()) && !!el.parentElement && [...el.parentElement.children].some(c => c !== el && /^\d{1,2}$/.test(c.textContent.trim())),
        consent: !!el.closest('[id*=cookie i],[class*=cookie i],[id*=consent i],[class*=consent i],[id*=onetrust i],[id*=cybot i]'),
        tab: role === 'tab', collapsed: el.getAttribute('aria-expanded') === 'false', nav: !!el.closest('nav, header, [role=navigation]'),
        selected: el.getAttribute('aria-selected') === 'true' || !!el.getAttribute('aria-current') || /\b(active|current|selected)\b/.test(cls),
        disabled: !!el.disabled || el.getAttribute('aria-disabled') === 'true' || /\bdisabled\b/.test(cls), visible,
      });
    }
  };
  visit(document);
  return out;
}
"""

CLICK_JS = r"""
key => {
  const find = root => {
    for (const el of root.querySelectorAll('*')) {
      if (el.__jm === key) return el;
      const inner = el.shadowRoot && find(el.shadowRoot);
      if (inner) return inner;
    }
  };
  const el = find(document);
  if (el) el.click();  // not a mouse click, so cookie banners covering the page don't get in the way
  return !!el;
}
"""

SCROLL_JS = r"""
() => {
  window.scrollTo(0, document.documentElement.scrollHeight);
  for (const el of document.querySelectorAll('div,ul,ol,section,main'))
    if (el.scrollHeight > el.clientHeight + 50 && /auto|scroll/.test(getComputedStyle(el).overflowY)) el.scrollTop = el.scrollHeight;
  window.dispatchEvent(new Event('scroll'));
}
"""

SIZE_JS = """() => {
  let n = document.body ? document.body.textContent.length : 0;
  for (const el of document.querySelectorAll('*')) if (el.shadowRoot) n += el.shadowRoot.textContent.length;
  return n;
}"""


@dataclass
class Snapshot:
    url: str
    status: int = 200
    frames: list = field(default_factory=list)  # COLLECT_JS results, one per frame, each with its "url"
    responses: list = field(default_factory=list)  # (url, parsed JSON) the page loaded
    html: str = ""
    next_pages: list = field(default_factory=list)


def find_chrome():
    configured = os.getenv("CHROME_PATH")
    if configured:
        return configured if os.path.exists(configured) else None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        path = shutil.which(name)
        if path:
            return path
    installed = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    installed += [os.path.join(os.environ[v], "Google", "Chrome", "Application", "chrome.exe")
                  for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA") if os.environ.get(v)]
    return next((path for path in installed if os.path.exists(path)), None)


_running = {}


def _browser():
    if _running.get("browser") and _running["browser"].is_connected():
        return _running["browser"]
    close()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise BrowserError("Playwright isn't installed: run `pip install -r requirements.txt`") from None
    playwright = sync_playwright().start()
    _running["playwright"] = playwright
    # The pages are untrusted: keep Chrome's sandbox on and don't hand it our secrets.
    env = {k: v for k, v in os.environ.items()
           if k != "CHAT_ID" and not re.search(r"token|secret|password|api_?key", k, re.I)}
    options = {"headless": True, "chromium_sandbox": True, "env": env}
    path = find_chrome()
    if path:
        options["executable_path"] = path
    try:
        _running["browser"] = playwright.chromium.launch(**options)
    except Exception as e:
        close()
        raise BrowserError("couldn't start Chrome: install Google Chrome or run `playwright install chromium` "
                           f"({str(e).splitlines()[0][:120]})") from None
    return _running["browser"]


def close():
    for name, method in (("browser", "close"), ("playwright", "stop")):
        thing = _running.pop(name, None)
        if thing:
            try:
                getattr(thing, method)()
            except Exception:  # noqa: BLE001 - it's going away anyway
                pass


atexit.register(close)


class Visit:
    """One look at one company: its own cookies and storage, and a time budget."""

    def __init__(self, seconds):
        self.deadline = time.monotonic() + seconds
        self.context = _browser().new_context(accept_downloads=False, service_workers="block", locale="en-US",
                                              viewport={"width": 1366, "height": 900})
        self.context.set_default_timeout(5000)
        self.context.route(re.compile(r"^[^?#]+\.(?:png|jpe?g|gif|webp|avif|woff2?|ttf|otf|mp4|webm|mp3)(?:[?#].*)?$", re.I),
                           lambda route: route.abort())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self.context.close()
        except Exception:  # noqa: BLE001
            pass

    def time_left(self):
        return self.deadline - time.monotonic()

    # ------------------------------------------------------------ loading

    def load(self, url):
        """All states of one URL that are worth reading: first as loaded, then after each click that changed it."""
        page = self.context.new_page()
        self._pending, self._activity, self._received = {}, time.monotonic(), []
        page.on("request", self._request_started)
        page.on("requestfinished", self._request_ended)
        page.on("requestfailed", self._request_ended)
        page.on("response", self._response)
        page.on("dialog", lambda dialog: dialog.dismiss())
        page.on("popup", lambda popup: popup.close())
        try:
            try:
                response = page.goto(url, wait_until="domcontentloaded",
                                     timeout=max(3, min(NAVIGATION_TIMEOUT, self.time_left())) * 1000)
            except Exception as e:
                reason = "the site took too long to answer" if "Timeout" in type(e).__name__ else "couldn't connect to the site"
                raise BrowserError(reason) from None
            status = response.status if response else 200
            self._settle(page, first=status < 400)
            if status >= 400:
                return [self._snapshot(page, status)]
            self._scroll(page)
            first = self._snapshot(page, status)
            return [first] + self._explore(page, first)
        finally:
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass

    def _request_started(self, request):
        if request.resource_type in ("fetch", "xhr", "document", "script"):
            self._pending[request] = time.monotonic()
            self._activity = time.monotonic()

    def _request_ended(self, request):
        if self._pending.pop(request, None):
            self._activity = time.monotonic()

    def _response(self, response):
        kind = response.headers.get("content-type", "")
        if "json" in kind or response.request.resource_type in ("fetch", "xhr") and "text/plain" in kind:
            self._received.append(response)

    def _settle(self, page, longest=SETTLE_MAX, quiet=QUIET, first=False):
        start = changed = time.monotonic()
        size = None
        while self.time_left() > 0:
            try:
                page.wait_for_timeout(200)
                new_size = sum(self._evaluate(frame, SIZE_JS) or 0 for frame in page.frames)
            except Exception:  # noqa: BLE001 - navigating
                return
            now = time.monotonic()
            if new_size != size:
                size, changed = new_size, now
            waiting = any(now - started < SETTLE_MAX for started in self._pending.values())  # ignore long-polling
            nearly_empty = first and (size or 0) < 200 and now - start < 2  # give apps a moment to draw something
            if now - start >= longest:
                return
            if not waiting and not nearly_empty and now - changed >= quiet and now - self._activity >= quiet:
                return

    @staticmethod
    def _evaluate(frame, script, *args):
        try:
            return frame.evaluate(script, *args)
        except Exception:  # noqa: BLE001 - the frame went away or refused
            return None

    def _scroll(self, page):
        """Infinite scroll and lazy loading."""
        size = sum(self._evaluate(frame, SIZE_JS) or 0 for frame in page.frames)
        for _ in range(15):
            if self.time_left() < 5:
                return
            for frame in page.frames:
                self._evaluate(frame, SCROLL_JS)
            self._settle(page, longest=3, quiet=0.5)
            new_size = sum(self._evaluate(frame, SIZE_JS) or 0 for frame in page.frames)
            if new_size == size:
                return
            size = new_size

    def _snapshot(self, page, status=200):
        snapshot = Snapshot(url=page.url, status=status)
        html = []
        for frame in page.frames:
            data = self._evaluate(frame, COLLECT_JS)
            if data is None:
                continue
            data["url"] = frame.url if frame.url.startswith("http") else page.url
            data["main"] = frame == page.main_frame
            for item in data["items"]:
                try:
                    urlparse(item["href"]).port  # raises on malformed links
                except ValueError:
                    item["href"] = ""
            snapshot.frames.append(data)
            try:
                html.append(frame.content())
            except Exception:  # noqa: BLE001
                pass
        snapshot.html = "\n".join(html)
        received, self._received = self._received[:60], []
        for response in received:
            try:
                if int(response.headers.get("content-length") or 0) < MAX_RESPONSE and response.request in self._pending:
                    continue  # still downloading
                snapshot.responses.append((response.url, json.loads(response.body())))
            except Exception:  # noqa: BLE001 - not JSON, or already discarded
                continue
        return snapshot

    # ------------------------------------------------------------ revealing more jobs

    @staticmethod
    def _action(control):
        """What clicking this would do: "more", "next", "tab", or None for things not to touch."""
        text, href = control["text"], control["href"]
        if control["disabled"] or words.APPLY_RE.search(text):
            return None
        label, _, rel = control["label"].partition("|")
        stays = not href or href.startswith("#") or href.lower().startswith("javascript:")
        if control["consent"]:
            return "consent" if control["visible"] and stays and words.DECLINE_COOKIES_RE.search(text) else None
        if control["visible"]:
            if control["digits"] and stays and not control["selected"]:
                return "next"
            if words.LOAD_MORE_RE.search(text) or label and words.LOAD_MORE_RE.search(label):
                return "more" if stays or not control["nav"] else None
            paging = re.search(r"paginat|pager|page-numbers|paging|pages", f"{control['cls']} {control['around']}", re.I)
            number = re.sub(r"^(?:page|seite|página|עמוד)\s*", "", text, flags=re.I)
            if paging and re.search(r"(?:^|[ _-])next(?:$|[ _-])", control["cls"], re.I):
                return "next"
            if (rel == "next" or label and words.NEXT_RE.search(label) and not re.search("slide", label, re.I)
                    or words.NEXT_RE.search(text) and (paging or len(text) > 1)):
                if not re.search(r"carousel|slider|swiper|slick", f"{control['cls']} {control['around']}", re.I):
                    return "next"
            if paging and re.fullmatch(r"\d{1,2}", number) and not control["selected"]:
                return "next"
        if control["nav"] or not stays:
            return None
        if control["tab"] and not control["selected"]:
            return "tab"
        if control["collapsed"] and text and not re.search(r"menu|language|search|cookie|share", text + label, re.I):
            return "tab"
        if re.search(r"(?:^|[ _-])(?:tab|filter)(?:$|[ _-])", control["cls"], re.I) and not control["selected"] and text:
            return "tab"
        if control["visible"] and 0 < len(text) <= 45 and not words.DONT_CLICK_RE.search(f"{text} {label}"):
            return "try"  # anything else that can be clicked might reveal roles
        return None

    def _explore(self, page, first):
        snapshots, clicked, last, start_url, more_clicks = [], set(), first, page.url, {}
        size = lambda snapshot: [i["text"] for frame in snapshot.frames for i in frame["items"]]
        last_text = size(last)
        tries = fruitless = 0
        for _ in range(MAX_CLICKS):
            if self.time_left() < 6:
                break
            choices = []
            for frame in page.frames:
                for control in self._evaluate(frame, CONTROLS_JS) or []:
                    action = self._action(control)
                    if not action:
                        continue
                    href, url = control["href"], control["url"]
                    if href and not href.startswith("#") and not href.lower().startswith("javascript:"):
                        if action in ("more", "next") and url.startswith("http"):
                            try:
                                urlparse(url).port
                                first.next_pages.append(url)
                            except ValueError:
                                pass  # a real link: read it as a page of its own
                        continue
                    if action == "try" and (tries >= 10 or fruitless >= 4):
                        continue
                    ident = (frame.url, action, control["text"], control["key"] if action in ("tab", "try") else "")
                    # "Load more" and "Next" are clicked for as long as they keep revealing things
                    if ident in clicked or more_clicks.get(ident, 0) >= MAX_CLICKS:
                        continue
                    choices.append(({"consent": 0, "more": 1, "next": 2, "tab": 3, "try": 4}[action], len(choices), frame, control, ident, action))
            if not choices:
                break
            _, _, frame, control, ident, action = min(choices)
            tries += action == "try"
            if not self._evaluate(frame, CLICK_JS, control["key"]):
                clicked.add(ident)
                continue
            self._settle(page, longest=5, quiet=0.25 if action == "try" else 0.5)
            if urlparse(page.url)[:3] != urlparse(start_url)[:3] and action != "next":
                break  # it was a link in disguise
            current = self._snapshot(page)
            text = size(current)
            if action in ("consent", "tab", "try") or text == last_text:
                clicked.add(ident)
            more_clicks[ident] = more_clicks.get(ident, 0) + 1
            if action == "try":
                fruitless = fruitless + 1 if text == last_text else 0
            if text != last_text:
                snapshots.append(current)
                last_text = text
        first.next_pages = list(dict.fromkeys(first.next_pages))
        return snapshots
