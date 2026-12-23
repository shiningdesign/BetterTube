"""BetterTube - a distraction-free, YouTube-only browser for study use.

* Navigation is locked to YouTube (plus Google sign-in pages).
* Shorts are blocked and hidden everywhere.
* Recommendations are removed: home feed, watch-page sidebar, end screens,
  autoplay-next, trending/explore.
* Channels listed in config.py (BLOCKED_CHANNELS) are blocked and hidden.
* Keeps working when YouTube is blocked in the Windows hosts file
  (config.py: BYPASS_HOSTS_FILE), so other browsers stay blocked.

Run:  pip install -r requirements.txt  &&  python bettertube.py
"""

import importlib.util
import ipaddress
import json
import os
import re
import socket
import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote_plus, unquote

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QLineEdit, QMainWindow, QToolBar

HOME_URL = "https://www.youtube.com/"
SUBSCRIPTIONS_URL = "https://www.youtube.com/feed/subscriptions"
PLAYLISTS_URL = "https://www.youtube.com/feed/playlists"
HISTORY_URL = "https://www.youtube.com/feed/history"
SEARCH_URL = "https://www.youtube.com/results?search_query="

# Domains the main window may navigate to. Video/image/script requests to
# other hosts (googlevideo.com, ytimg.com, ...) are sub-resources and are
# not affected by this list.
ALLOWED_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    # Needed only so you can sign in to your account:
    "accounts.google.com",
    "consent.google.com",
    "gds.google.com",
)

# YouTube pages that are pure recommendation feeds.
BLOCKED_PATHS = ("/feed/trending", "/feed/explore")



# --------------------------------------------------------------------------
# User config: config.py next to this file when run from source. In the packed
# .exe the settings are compiled in at build time (see build.py) and no
# external config.py is read, so they cannot be changed by editing a file.
# --------------------------------------------------------------------------
FROZEN = getattr(sys, "frozen", False)  # True when packed with PyInstaller
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.py"
# icon.ico sits next to this file, or inside the bundle when packed.
ICON_PATH = Path(getattr(sys, "_MEIPASS", APP_DIR)) / "icon.ico"
CONFIG_ERROR = ""


def load_config():
    """Read the settings in config.py; returns {} if absent/broken."""
    global CONFIG_ERROR
    try:
        if FROZEN:
            try:
                module = importlib.import_module("bettertube_config")
            except ImportError:
                return {}
        elif not CONFIG_PATH.exists():
            return {}
        else:
            spec = importlib.util.spec_from_file_location(
                "bettertube_config", CONFIG_PATH)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        return {k: v for k, v in vars(module).items() if k.isupper()}
    except Exception as exc:  # a typo in config.py must not kill the app
        CONFIG_ERROR = f"config.py error, its settings are ignored: {exc}"
        return {}


CONFIG = load_config()


def parse_channels(entries):
    """Sort entries into handles (@name), channel IDs (UC...) and display names."""
    handles, ids, names = set(), set(), set()
    for raw in entries:
        entry = str(raw).strip()
        match = re.search(r"youtube\.com/(.+)", entry, re.I)
        if match:  # a pasted channel URL
            parts = unquote(match.group(1)).split("?")[0].strip("/").split("/")
            if parts[0].startswith("@"):
                entry = parts[0]
            elif parts[0] in ("channel", "c", "user") and len(parts) > 1:
                entry = parts[1]
            else:
                entry = parts[-1]
        if not entry:
            continue
        if entry.startswith("@"):
            handles.add(entry.lower())
        elif re.fullmatch(r"UC[\w-]{22}", entry):
            ids.add(entry)
        else:
            names.add(entry.lower())
    return {"handles": sorted(handles), "ids": sorted(ids), "names": sorted(names)}


BLOCKED = parse_channels(CONFIG.get("BLOCKED_CHANNELS", []))


def channel_blocked(path: str) -> bool:
    """True for /@handle/... or /channel/UC... pages of a blocked channel."""
    parts = unquote(path).strip("/").split("/")
    if parts[0].lower() in BLOCKED["handles"]:
        return True
    return parts[0] == "channel" and len(parts) > 1 and parts[1] in BLOCKED["ids"]


# --------------------------------------------------------------------------
# Hosts-file bypass
#
# If YouTube is blocked for the whole PC with hosts-file lines such as
# "127.1.1.1 youtube.com", look the real address up directly from a public
# DNS server and hand it to this app's browser engine only. Every other
# browser keeps obeying the hosts file.
# --------------------------------------------------------------------------
YOUTUBE_HOSTS = (
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "accounts.youtube.com",
    "consent.youtube.com",
    "www.youtube-nocookie.com",
    "youtubei.googleapis.com",
    "i.ytimg.com",
    "s.ytimg.com",
    "yt3.ggpht.com",
)
BYPASS_ERROR = ""


def _is_dead_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return addr.is_loopback or addr.is_unspecified


def _system_blocked(host: str) -> bool:
    """True if this PC resolves the host to a loopback / null address."""
    try:
        return _is_dead_ip(socket.gethostbyname(host))
    except OSError:
        return False


def _doh_lookup(host: str):
    """Real IPv4 address via DNS-over-HTTPS (servers addressed by IP)."""
    for url in ("https://1.1.1.1/dns-query?type=A&name=",
                "https://8.8.8.8/resolve?type=A&name="):
        try:
            req = urllib.request.Request(
                url + host, headers={"accept": "application/dns-json"})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.load(resp)
            for answer in data.get("Answer", []):
                if answer.get("type") == 1:
                    return answer["data"]
        except Exception:
            continue
    return None


def _parse_dns_answer(data: bytes, query: bytes):
    if data[:2] != query[:2]:
        return None
    pos = len(query)  # header + the echoed question
    for _ in range(int.from_bytes(data[6:8], "big")):
        while data[pos] != 0 and data[pos] & 0xC0 != 0xC0:
            pos += data[pos] + 1
        pos += 2 if data[pos] & 0xC0 == 0xC0 else 1
        rtype = int.from_bytes(data[pos:pos + 2], "big")
        rdlen = int.from_bytes(data[pos + 8:pos + 10], "big")
        pos += 10
        if rtype == 1 and rdlen == 4:
            return socket.inet_ntoa(data[pos:pos + 4])
        pos += rdlen
    return None


def _udp_lookup(host: str):
    """Fallback: plain DNS query sent straight to a public resolver."""
    query = (os.urandom(2) + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
             + b"".join(bytes([len(p)]) + p.encode() for p in host.split("."))
             + b"\x00\x00\x01\x00\x01")
    for server in ("1.1.1.1", "8.8.8.8"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(2)
                sock.sendto(query, (server, 53))
                ip = _parse_dns_answer(sock.recvfrom(1024)[0], query)
            if ip:
                return ip
        except Exception:
            continue
    return None


def hosts_bypass_rules() -> str:
    """Chromium --host-resolver-rules value for hosts blocked on this PC."""
    global BYPASS_ERROR
    rules, failed = [], []
    for host in YOUTUBE_HOSTS:
        if not _system_blocked(host):
            continue
        ip = _doh_lookup(host) or _udp_lookup(host)
        if ip and not _is_dead_ip(ip):
            rules.append(f"MAP {host} {ip}")
        else:
            failed.append(host)
    if failed:
        BYPASS_ERROR = ("Blocked in the hosts file and the real address could "
                        "not be looked up: " + ", ".join(failed))
    return ", ".join(rules)


def host_allowed(host: str) -> bool:
    host = host.lower()
    if any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS):
        return True
    # Regional sign-in hosts, e.g. accounts.google.com.sg
    return re.fullmatch(r"accounts\.google\.[a-z.]{2,6}", host) is not None


def path_blocked(path: str) -> bool:
    p = path.rstrip("/").lower()
    if p == "/shorts" or p.startswith("/shorts/") or p.endswith("/shorts"):
        return True
    return p in BLOCKED_PATHS


def url_allowed(url: QUrl) -> bool:
    if url.scheme() == "about":
        return True
    if url.scheme() != "https" or not host_allowed(url.host()):
        return False
    if "youtu" in url.host().lower() and (
            path_blocked(url.path()) or channel_blocked(url.path())):
        return False
    return True


# --------------------------------------------------------------------------
# Injected into every YouTube page
# --------------------------------------------------------------------------
HIDE_CSS = """
/* ---------- Shorts ---------- */
ytd-reel-shelf-renderer,
ytd-rich-shelf-renderer[is-shorts],
ytd-rich-section-renderer:has([is-shorts]),
grid-shelf-view-model:has(a[href^="/shorts/"]),
ytm-shorts-lockup-view-model,
ytm-shorts-lockup-view-model-v2,
ytd-video-renderer:has(a[href^="/shorts/"]),
ytd-grid-video-renderer:has(a[href^="/shorts/"]),
ytd-rich-item-renderer:has(a[href^="/shorts/"]),
ytd-compact-video-renderer:has(a[href^="/shorts/"]),
ytd-notification-renderer:has(a[href^="/shorts/"]),
ytd-guide-entry-renderer:has(a[title="Shorts"]),
ytd-mini-guide-entry-renderer[aria-label="Shorts"],
a[href^="/shorts/"],

/* ---------- Recommendations ---------- */
/* home feed */
ytd-browse[page-subtype="home"] ytd-rich-grid-renderer,
ytd-browse[page-subtype="home"] ytd-feed-filter-chip-bar-renderer,
/* "up next" sidebar on the watch page (playlist panel is kept) */
#related,
ytd-watch-next-secondary-results-renderer,
/* end-of-video suggestions, pause overlay, autoplay countdown */
.html5-endscreen,
.ytp-endscreen-content,
.ytp-ce-element,
.ytp-suggestion-set,
.ytp-fullscreen-grid,
.ytp-pause-overlay,
.ytp-autonav-endscreen-upnext-container,
/* "people also watched" / "for you" shelves in search results */
ytd-search ytd-shelf-renderer,
ytd-search ytd-horizontal-card-list-renderer,
/* trending / explore in the left menu */
ytd-guide-section-renderer:has(a[href^="/feed/trending"]),
ytd-guide-entry-renderer:has(a[href^="/feed/trending"]),
ytd-guide-entry-renderer:has(a[href^="/feed/explore"]),
ytd-mini-guide-entry-renderer:has(a[href^="/feed/trending"]) {
    display: none !important;
}

/* Videos / channels from BLOCKED_CHANNELS (tagged by the script below) */
[data-bt-blocked] {
    display: none !important;
}

/* Friendly placeholder where the home feed used to be */
ytd-browse[page-subtype="home"] #primary::before {
    content: "BetterTube \\2014  search for what you want to learn.";
    display: block;
    padding: 96px 24px;
    text-align: center;
    font: 400 20px Roboto, Arial, sans-serif;
    color: #888;
}
"""

INJECT_JS = r"""
(function () {
    if (!/(^|\.)youtube\.com$/.test(location.hostname)) return;
    const CSS = __CSS__;
    const BLOCK = __BLOCK__;
    const HAS_BLOCK = BLOCK.handles.length + BLOCK.ids.length + BLOCK.names.length > 0;

    function addStyle() {
        if (!document.documentElement) return false;
        if (document.getElementById('bettertube-style')) return true;
        const s = document.createElement('style');
        s.id = 'bettertube-style';
        s.textContent = CSS;
        (document.head || document.documentElement).appendChild(s);
        return true;
    }
    if (!addStyle()) {
        new MutationObserver(function (_m, obs) {
            if (addStyle()) obs.disconnect();
        }).observe(document, { childList: true, subtree: true });
    }
    document.addEventListener('DOMContentLoaded', addStyle);

    const LABELLED = 'yt-chip-cloud-chip-renderer, yt-tab-shape, ' +
        'ytd-guide-entry-renderer, ytd-mini-guide-entry-renderer';

    // ----- blocked channels -----
    const CARDS = 'ytd-video-renderer, ytd-rich-item-renderer, ' +
        'ytd-grid-video-renderer, ytd-compact-video-renderer, ' +
        'ytd-channel-renderer, ytd-playlist-renderer, ytd-radio-renderer, ' +
        'ytd-playlist-video-renderer, ytd-playlist-panel-video-renderer, ' +
        'ytd-guide-entry-renderer, yt-lockup-view-model';
    const NAME_LABELS = 'ytd-channel-name #text, ' +
        '[class*="metadata-view-model"][class*="metadata-text"]';

    function linkBlocked(href) {
        let parts;
        try { parts = decodeURIComponent(href || '').split('?')[0].split('/'); }
        catch (e) { return false; }
        const seg = parts[1] || '';
        if (seg.charAt(0) === '@') return BLOCK.handles.includes(seg.toLowerCase());
        if (seg === 'channel') return BLOCK.ids.includes(parts[2] || '');
        return false;
    }
    function nameBlocked(text) {
        return BLOCK.names.includes((text || '').trim().toLowerCase());
    }
    function elBlocked(el) {
        const links = el.querySelectorAll('a[href^="/@"], a[href^="/channel/"]');
        for (const a of links) {
            if (linkBlocked(a.getAttribute('href')) || nameBlocked(a.textContent)) return true;
        }
        if (!BLOCK.names.length) return false;
        for (const n of el.querySelectorAll(NAME_LABELS)) {
            if (nameBlocked(n.textContent)) return true;
        }
        return false;
    }
    function currentPageBlocked() {
        const path = location.pathname;
        if (path === '/watch') {
            const owner = document.querySelector(
                'ytd-watch-flexy:not([hidden]) ytd-video-owner-renderer');
            return owner ? elBlocked(owner) : false;
        }
        if (linkBlocked(path)) return true;
        if (/^\/(@|channel\/|c\/|user\/)/.test(path)) {
            const h = document.querySelector('yt-page-header-view-model h1');
            return h ? nameBlocked(h.textContent) : false;
        }
        return false;
    }
    function enforceBlockedChannels() {
        document.querySelectorAll(CARDS).forEach(function (card) {
            card.toggleAttribute('data-bt-blocked', elBlocked(card));
        });
        if (currentPageBlocked()) {
            document.querySelectorAll('video').forEach(function (v) { v.pause(); });
            location.replace('/');   // full reload so no stale page data survives
        }
    }

    setInterval(function () {
        addStyle();
        if (HAS_BLOCK) enforceBlockedChannels();
        // Keep "autoplay next video" switched off.
        const auto = document.querySelector(
            '.ytp-autonav-toggle-button[aria-checked="true"]');
        if (auto) auto.click();
        // Hide Shorts chips / tabs / menu entries that only differ by label.
        document.querySelectorAll(LABELLED).forEach(function (el) {
            if (el.textContent.trim() === 'Shorts') el.style.display = 'none';
        });
    }, 1000);
})();
""".replace("__CSS__", json.dumps(HIDE_CSS)).replace("__BLOCK__", json.dumps(BLOCKED))


class YouTubePage(QWebEnginePage):
    """A page that refuses to leave YouTube."""

    blocked = Signal(str)

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame or url_allowed(url):
            return True
        self.blocked.emit(url.toString())
        return False

    def createWindow(self, _window_type):
        # Links that want a new tab/window open in this same page instead
        # (and still go through acceptNavigationRequest).
        return self


class BetterTube(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BetterTube")
        self.resize(1360, 860)

        # Persistent profile so your sign-in survives restarts.
        self.profile = QWebEngineProfile("BetterTube", self)
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        # Google refuses sign-in from browsers that announce an embedded engine.
        ua = re.sub(r"\s*QtWebEngine/\S+", "", self.profile.httpUserAgent())
        self.profile.setHttpUserAgent(ua)

        script = QWebEngineScript()
        script.setName("bettertube")
        script.setSourceCode(INJECT_JS)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(False)
        self.profile.scripts().insert(script)

        self.page = YouTubePage(self.profile, self)
        settings = self.page.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.setCentralWidget(self.view)

        self._build_toolbar()

        self.page.blocked.connect(self._on_blocked)
        self.page.fullScreenRequested.connect(self._on_fullscreen)
        self.view.urlChanged.connect(self._on_url_changed)
        self.view.titleChanged.connect(
            lambda t: self.setWindowTitle(f"{t} - BetterTube" if t else "BetterTube"))

        self._was_maximized = False
        if CONFIG_ERROR or BYPASS_ERROR:
            self.statusBar().showMessage(CONFIG_ERROR or BYPASS_ERROR)
        self.view.setUrl(QUrl(HOME_URL))

    # ---------------------------------------------------------------- UI
    def _build_toolbar(self):
        tb = QToolBar("Navigation", self)
        tb.setMovable(False)
        self.addToolBar(tb)
        self.toolbar = tb

        def add(text, slot, shortcut=None):
            act = QAction(text, self)
            act.triggered.connect(slot)
            if shortcut:
                act.setShortcut(QKeySequence(shortcut))
            tb.addAction(act)
            return act

        add("\u2190", self.view.back, "Alt+Left").setToolTip("Back")
        add("\u2192", self.view.forward, "Alt+Right").setToolTip("Forward")
        add("\u27f3", self.view.reload, "F5").setToolTip("Reload")
        add("Home", lambda: self.view.setUrl(QUrl(HOME_URL)), "Alt+Home")

        self.address = QLineEdit(self)
        self.address.setPlaceholderText("Search YouTube or paste a YouTube link")
        self.address.setClearButtonEnabled(True)
        self.address.returnPressed.connect(self._on_address_entered)
        tb.addWidget(self.address)

        focus = QAction(self)
        focus.setShortcut(QKeySequence("Ctrl+L"))
        focus.triggered.connect(
            lambda: (self.address.setFocus(), self.address.selectAll()))
        self.addAction(focus)

        add("Subscriptions", lambda: self.view.setUrl(QUrl(SUBSCRIPTIONS_URL)))
        add("Playlists", lambda: self.view.setUrl(QUrl(PLAYLISTS_URL)))
        add("History", lambda: self.view.setUrl(QUrl(HISTORY_URL)))

    # ------------------------------------------------------------- slots
    def _on_address_entered(self):
        text = self.address.text().strip()
        if not text:
            return
        url = None
        if " " not in text and re.search(r"youtu\.?be", text, re.I):
            candidate = QUrl.fromUserInput(text)
            if candidate.scheme() == "http":
                candidate.setScheme("https")
            if host_allowed(candidate.host()):
                url = candidate
        if url is None:
            url = QUrl(SEARCH_URL + quote_plus(text))
        self.view.setUrl(url)
        self.view.setFocus()

    def _on_url_changed(self, url: QUrl):
        # YouTube is a single-page app, so in-page navigation never reaches
        # acceptNavigationRequest. Catch Shorts / trending here instead.
        if "youtu" in url.host().lower():
            reason = ("Shorts / recommendation feed" if path_blocked(url.path())
                      else "channel in config.py" if channel_blocked(url.path())
                      else "")
            if reason:
                self.statusBar().showMessage(f"Blocked: {reason}", 4000)
                self.view.setUrl(QUrl(HOME_URL))
                return
        if not self.address.hasFocus():
            self.address.setText(url.toString())
            self.address.setCursorPosition(0)

    def _on_blocked(self, url: str):
        self.statusBar().showMessage(f"Blocked: {url}", 5000)

    def _on_fullscreen(self, request):
        request.accept()
        if request.toggleOn():
            self._was_maximized = self.isMaximized()
            self.toolbar.hide()
            self.statusBar().hide()
            self.showFullScreen()
        else:
            self.toolbar.show()
            self.statusBar().show()
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()

    def closeEvent(self, event):
        # The page must be destroyed before its profile.
        self.view.setPage(None)
        self.page.deleteLater()
        super().closeEvent(event)


def main():
    if CONFIG.get("BYPASS_HOSTS_FILE", True):
        rules = hosts_bypass_rules()
        if rules:
            # Must be set before QApplication starts the browser engine.
            flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
            os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (
                f'{flags} --host-resolver-rules="{rules}"'.strip())
    if sys.platform == "win32":
        # Give the taskbar our own icon instead of the generic Python one.
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BetterTube")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("BetterTube")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    window = BetterTube()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
