import sys
import json
import os
import tempfile
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime
from PyQt6.QtCore import QUrl, Qt, QTimer, QThread, pyqtSignal, QStringListModel
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QToolBar, QLineEdit,
    QTabWidget, QPushButton, QStatusBar, QMenu,
    QMessageBox, QWidget, QHBoxLayout, QCompleter,
    QLabel, QProgressBar
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings

CURRENT_VERSION = "2.1.1"
GITHUB_USER = "astoundsphere"
GITHUB_REPO = "Astound-Explorer"
VERSION_URL = f"https://githubusercontent.com{GITHUB_USER}/{GITHUB_REPO}/main/version.json"

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "astound_data.json")
GOOGLE_HOME = "https://google.com"

class LiveSearchWorker(QThread):
    suggestions_ready = pyqtSignal(list)

    def __init__(self, query):
        super().__init__()
        self.query = query

    def run(self):
        try:
            encoded = urllib.parse.quote(self.query)
            base = "https://google.com"
            url = f"{base}?client=firefox&q={encoded}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list) and len(data) > 1:
                    self.suggestions_ready.emit(data[1][:8])
        except Exception:
            pass

class AstoundTab(QWebEngineView):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window

        settings = self.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)

        self.urlChanged.connect(lambda qurl: self.main_window.on_url_changed(qurl, self))
        self.titleChanged.connect(lambda title: self.main_window.on_title_changed(title, self))
        self.loadProgress.connect(lambda p: self.main_window.update_progress(p, self))
        self.loadFinished.connect(lambda ok: self.main_window.on_load_finished(self))

    def createWindow(self, _type):
        return self.main_window.add_new_tab()

class AstoundExplorer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Astound Explorer")
        self.resize(1340, 860)

        self.data = self.load_data()
        self.is_loading = False
        self.search_worker = None

        # High-efficiency low-bloat Chromium profile with standard Chrome User-Agent
        profile = QWebEngineProfile.defaultProfile()
        profile.setHttpUserAgent(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
        profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        profile.setHttpCacheMaximumSize(64 * 1024 * 1024)
        profile.downloadRequested.connect(self.handle_download)

        # Tab Bar Setup
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.current_tab_changed)
        self.setCentralWidget(self.tabs)

        # Main Navigation Toolbar
        self.navbar = QToolBar("Navigation")
        self.navbar.setMovable(False)
        self.navbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(self.navbar)

        self.back_btn = self.create_nav_btn("◀", "Back (Alt+Left)", lambda: self.current_browser().back())
        self.forward_btn = self.create_nav_btn("▶", "Forward (Alt+Right)", lambda: self.current_browser().forward())
        self.navbar.addWidget(self.back_btn)
        self.navbar.addWidget(self.forward_btn)

        # Unified Address Capsule
        self.url_capsule = QWidget()
        self.url_capsule.setObjectName("UrlCapsule")
        capsule_layout = QHBoxLayout(self.url_capsule)
        capsule_layout.setContentsMargins(10, 0, 6, 0)
        capsule_layout.setSpacing(6)

        self.security_badge = QLabel("🔒")
        self.security_badge.setObjectName("SecurityBadge")
        self.security_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.security_badge.setToolTip("Connection Security")
        capsule_layout.addWidget(self.security_badge)

        self.url_bar = QLineEdit()
        self.url_bar.setObjectName("AddressInput")
        self.url_bar.setPlaceholderText("Search Google or type a URL...")
        self.url_bar.returnPressed.connect(self.navigate_to_url)
        self.url_bar.textEdited.connect(self.on_search_text_edited)
        capsule_layout.addWidget(self.url_bar)

        # Live Search Autocomplete
        self.completer_model = QStringListModel()
        self.completer = QCompleter(self.completer_model, self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.completer.activated.connect(self.on_suggestion_selected)
        self.url_bar.setCompleter(self.completer)

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(150)
        self.search_timer.timeout.connect(self.fetch_live_suggestions)

        self.fav_add_btn = QPushButton("☆")
        self.fav_add_btn.setObjectName("InlineBtn")
        self.fav_add_btn.setFixedSize(26, 26)
        self.fav_add_btn.setToolTip("Bookmark this tab (Ctrl+D)")
        self.fav_add_btn.clicked.connect(self.toggle_bookmark)
        capsule_layout.addWidget(self.fav_add_btn)

        self.reload_btn = QPushButton("↻")
        self.reload_btn.setObjectName("InlineBtn")
        self.reload_btn.setFixedSize(26, 26)
        self.reload_btn.setToolTip("Reload / Stop (F5)")
        self.reload_btn.clicked.connect(self.reload_or_stop)
        capsule_layout.addWidget(self.reload_btn)

        self.navbar.addWidget(self.url_capsule)

        # Utility Cluster
        self.home_btn = self.create_nav_btn("⌂", "Home (Google)", self.navigate_home)
        self.navbar.addWidget(self.home_btn)

        self.hub_btn = self.create_nav_btn("★", "Favourites, History & Downloads (Ctrl+H)", None)
        self.hub_menu = QMenu(self)
        self.hub_btn.setMenu(self.hub_menu)
        self.hub_menu.aboutToShow.connect(self.populate_hub_menu)
        self.navbar.addWidget(self.hub_btn)

        self.new_tab_btn = self.create_nav_btn("+", "New Tab (Ctrl+T)", lambda: self.add_new_tab())
        self.new_tab_btn.setObjectName("AccentNavBtn")
        self.navbar.addWidget(self.new_tab_btn)

        self.tools_btn = self.create_nav_btn("⚙", "Settings, Themes & Updates", None)
        self.tools_menu = QMenu(self)
        self.tools_btn.setMenu(self.tools_menu)
        self.setup_tools_menu()
        self.navbar.addWidget(self.tools_btn)

        # Bookmarks / Favourites Bar
        self.addToolBarBreak()
        self.bookmarks_bar = QToolBar("Favourites Bar")
        self.bookmarks_bar.setMovable(False)
        self.bookmarks_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(self.bookmarks_bar)
        self.refresh_bookmarks_bar()

        # Thin Progress Line
        self.progress_bar = QProgressBar(self)
        self.progress_bar.setMaximumHeight(3)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        self.addToolBarBreak()
        prog_bar_holder = QToolBar("Progress")
        prog_bar_holder.setMovable(False)
        prog_bar_holder.setStyleSheet("QToolBar { border: none; padding: 0; margin: 0; background: transparent; }")
        prog_bar_holder.addWidget(self.progress_bar)
        self.addToolBar(prog_bar_holder)

        # Status Bar with Zoom Indicator
        self.status = QStatusBar()
        self.zoom_label = QLabel("100%")
        self.zoom_label.setStyleSheet("padding: 0 10px; font-weight: 600;")
        self.status.addPermanentWidget(self.zoom_label)
        self.setStatusBar(self.status)

        self.setup_shortcuts()
        self.apply_theme(self.data.get("theme", "crystal"))

        self.add_new_tab(QUrl(GOOGLE_HOME), "Google")

    def create_nav_btn(self, text, tooltip, callback):
        btn = QPushButton(text)
        btn.setObjectName("NavBtn")
        btn.setFixedSize(32, 32)
        btn.setToolTip(tooltip)
        if callback:
            btn.clicked.connect(callback)
        return btn

    def load_data(self):
        default_data = {
            "theme": "crystal",
            "live_search": True,
            "bookmarks": [
                {"title": "Google", "url": "https://google.com"},
                {"title": "YouTube", "url": "https://youtube.com"},
                {"title": "Wikipedia", "url": "https://wikipedia.org"}
            ],
            "history": [],
            "downloads": []
        }
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    default_data.update(loaded)
                    return default_data
            except Exception:
                return default_data
        return default_data

    def save_data(self):
        try:
            with open(DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except Exception:
            pass

    def on_search_text_edited(self, text):
        if not self.data.get("live_search", True):
            self.completer_model.setStringList([])
            return
        text = text.strip()
        if len(text) >= 2 and "://" not in text and "." not in text:
            self.search_timer.start()
        else:
            self.completer_model.setStringList([])

    def fetch_live_suggestions(self):
        query = self.url_bar.text().strip()
        if not query or not self.data.get("live_search", True):
            return
        self.search_worker = LiveSearchWorker(query)
        self.search_worker.suggestions_ready.connect(self.show_live_suggestions)
        self.search_worker.start()

    def show_live_suggestions(self, suggestions):
        if self.url_bar.hasFocus() and suggestions:
            self.completer_model.setStringList(suggestions)
            self.completer.complete()

    def on_suggestion_selected(self, text):
        self.url_bar.setText(text)
        self.navigate_to_url()

    def handle_download(self, download):
        downloads_dir = os.path.join(os.path.expanduser("~"), "Downloads")
        filename = download.downloadFileName()
        download.setDownloadDirectory(downloads_dir)
        download.accept()
        self.status.showMessage(f"Downloading {filename} to Downloads folder...", 5000)
        timestamp = datetime.now().strftime("%H:%M")
        self.data["downloads"].insert(0, {"file": filename, "time": timestamp})
        self.data["downloads"] = self.data["downloads"][:25]
        self.save_data()

    def toggle_bookmark(self):
        browser = self.current_browser()
        if not browser:
            return
        url = browser.url().toString()
        title = browser.title() or url

        existing = [b for b in self.data["bookmarks"] if b["url"] == url]
        if existing:
            self.data["bookmarks"] = [b for b in self.data["bookmarks"] if b["url"] != url]
            self.status.showMessage("Removed from Favourites", 3000)
        else:
            self.data["bookmarks"].append({"title": title[:26], "url": url})
            self.status.showMessage("Saved to Favourites", 3000)

        self.save_data()
        self.update_star_icon(url)
        self.refresh_bookmarks_bar()

    def update_star_icon(self, current_url):
        is_saved = any(b["url"] == current_url for b in self.data["bookmarks"])
        self.fav_add_btn.setText("★" if is_saved else "☆")
        self.fav_add_btn.setStyleSheet("color: #F1C40F;" if is_saved else "")

    def refresh_bookmarks_bar(self):
        self.bookmarks_bar.clear()
        for bm in self.data["bookmarks"]:
            btn = QPushButton(bm["title"])
            btn.setObjectName("BookmarkItem")
            btn.setToolTip(bm["url"])
            btn.clicked.connect(lambda checked, u=bm["url"]: self.current_browser().setUrl(QUrl(u)))
            self.bookmarks_bar.addWidget(btn)

    def on_load_finished(self, browser):
        if browser == self.current_browser():
            self.is_loading = False
            self.reload_btn.setText("↻")
            self.progress_bar.hide()
            self.update_nav_buttons()

        url = browser.url().toString()
        title = browser.title() or url
        if not url or url.startswith("about:"):
            return
        if self.data["history"] and self.data["history"][0]["url"] == url:
            return

        timestamp = datetime.now().strftime("%H:%M")
        self.data["history"].insert(0, {"title": title[:40], "url": url, "time": timestamp})
        self.data["history"] = self.data["history"][:60]
        self.save_data()

    def update_nav_buttons(self):
        browser = self.current_browser()
        if browser:
            self.back_btn.setEnabled(browser.history().canGoBack())
            self.forward_btn.setEnabled(browser.history().canGoForward())

    def reload_or_stop(self):
        browser = self.current_browser()
        if not browser:
            return
        if self.is_loading:
            browser.stop()
        else:
            browser.reload()

    def populate_hub_menu(self):
        self.hub_menu.clear()

        fav_menu = self.hub_menu.addMenu("★ Favourites & Bookmarks")
        add_action = fav_menu.addAction("Bookmark Current Page (Ctrl+D)")
        add_action.triggered.connect(self.toggle_bookmark)
        fav_menu.addSeparator()
        for bm in self.data["bookmarks"]:
            act = fav_menu.addAction(bm["title"])
            act.triggered.connect(lambda checked, u=bm["url"]: self.current_browser().setUrl(QUrl(u)))

        hist_menu = self.hub_menu.addMenu("🕒 History")
        if not self.data["history"]:
            empty_h = hist_menu.addAction("(No history yet)")
            empty_h.setEnabled(False)
        else:
            for item in self.data["history"][:15]:
                act = hist_menu.addAction(f"[{item['time']}] {item['title']}")
                act.triggered.connect(lambda checked, u=item["url"]: self.current_browser().setUrl(QUrl(u)))
            hist_menu.addSeparator()
            clear_act = hist_menu.addAction("Clear Browsing History")
            clear_act.triggered.connect(self.clear_history)

        dl_menu = self.hub_menu.addMenu("⬇ Recent Downloads")
        if not self.data.get("downloads"):
            empty_d = dl_menu.addAction("(No downloads yet)")
            empty_d.setEnabled(False)
        else:
            for d in self.data["downloads"][:10]:
                act = dl_menu.addAction(f"[{d['time']}] {d['file']}")
                act.setEnabled(False)

    def clear_history(self):
        self.data["history"] = []
        self.save_data()
        self.status.showMessage("Browsing history cleared.", 3000)

    def setup_tools_menu(self):
        theme_menu = self.tools_menu.addMenu("🎨 Browser Theme")
        crystal_act = theme_menu.addAction("Crystal Glass (Gloss)")
        crystal_act.triggered.connect(lambda: self.switch_theme("crystal"))
        royale_act = theme_menu.addAction("Retro Royale Blue")
        royale_act.triggered.connect(lambda: self.switch_theme("royale"))
        dark_act = theme_menu.addAction("Midnight Dark")
        dark_act.triggered.connect(lambda: self.switch_theme("dark"))

        self.live_search_act = self.tools_menu.addAction("⚡ Enable Live Search Suggestions")
        self.live_search_act.setCheckable(True)
        self.live_search_act.setChecked(self.data.get("live_search", True))
        self.live_search_act.triggered.connect(self.toggle_live_search)

        toggle_bar = self.tools_menu.addAction("Show / Hide Favourites Bar")
        toggle_bar.triggered.connect(lambda: self.bookmarks_bar.setVisible(not self.bookmarks_bar.isVisible()))

        zoom_menu = self.tools_menu.addMenu("🔍 Page Zoom")
        zoom_in = zoom_menu.addAction("Zoom In (Ctrl++)")
        zoom_in.triggered.connect(lambda: self.change_zoom(0.1))
        zoom_out = zoom_menu.addAction("Zoom Out (Ctrl+-)")
        zoom_out.triggered.connect(lambda: self.change_zoom(-0.1))
        zoom_reset = zoom_menu.addAction("Reset Zoom 100% (Ctrl+0)")
        zoom_reset.triggered.connect(lambda: self.reset_zoom())

        clear_hist = self.tools_menu.addAction("Delete Browsing History...")
        clear_hist.triggered.connect(self.clear_history)

        self.tools_menu.addSeparator()

        update_act = self.tools_menu.addAction("🔄 Check for Updates...")
        update_act.triggered.connect(self.check_for_updates)

        about_act = self.tools_menu.addAction("About Astound Explorer")
        about_act.triggered.connect(self.show_about_dialog)

    def check_for_updates(self):
        try:
            self.status.showMessage("Checking GitHub for updates...", 3000)
            req = urllib.request.Request(VERSION_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                info = json.loads(resp.read().decode("utf-8"))
                latest_ver = info.get("version", CURRENT_VERSION)
                download_url = info.get("exe_url", "")

            if latest_ver == CURRENT_VERSION:
                QMessageBox.information(
                    self, "Up to Date",
                    f"Astound Explorer (v{CURRENT_VERSION}) is already up to date!"
                )
                return

            reply = QMessageBox.question(
                self, "Update Available",
                f"Astound Explorer <b>v{latest_ver}</b> is available!<br>"
                "Would you like to download and restart to apply the update now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes or not download_url:
                return

            if not getattr(sys, "frozen", False):
                QMessageBox.information(
                    self, "Script Mode",
                    "Auto-update replaces the packaged AstoundExplorer.exe binary."
                )
                return

            self.status.showMessage(f"Downloading v{latest_ver}...", 10000)
            QApplication.processEvents()
            temp_exe = os.path.join(tempfile.gettempdir(), "AstoundExplorer_new.exe")
            urllib.request.urlretrieve(download_url, temp_exe)

            current_exe = sys.executable
            bat_path = os.path.join(tempfile.gettempdir(), "astound_updater.bat")
            with open(bat_path, "w") as bat:
                bat.write(
                    f'@echo off\n'
                    f'timeout /t 2 /nobreak > nul\n'
                    f'move /y "{temp_exe}" "{current_exe}"\n'
                    f'start "" "{current_exe}"\n'
                    f'del "%~f0"\n'
                )

            subprocess.Popen(["cmd", "/c", bat_path], creationflags=0x08000000)
            QApplication.quit()
        except Exception as e:
            QMessageBox.warning(self, "Update Check Failed", f"Could not check for updates:\n{e}")

    def toggle_live_search(self, checked):
        self.data["live_search"] = checked
        self.save_data()
        state = "enabled" if checked else "disabled"
        self.status.showMessage(f"Google Live Search {state}.", 3000)

    def change_zoom(self, delta):
        browser = self.current_browser()
        if browser:
            new_zoom = max(0.5, min(2.5, browser.zoomFactor() + delta))
            browser.setZoomFactor(new_zoom)
            self.zoom_label.setText(f"{int(round(new_zoom * 100))}%")

    def reset_zoom(self):
        browser = self.current_browser()
        if browser:
            browser.setZoomFactor(1.0)
            self.zoom_label.setText("100%")

    def switch_theme(self, theme_name):
        self.data["theme"] = theme_name
        self.save_data()
        self.apply_theme(theme_name)
        names = {"crystal": "Crystal Glass", "royale": "Retro Royale Blue", "dark": "Midnight Dark"}
        self.status.showMessage(f"Theme applied: {names.get(theme_name, theme_name)}", 3000)

    def show_about_dialog(self):
        QMessageBox.about(
            self,
            "About Astound Explorer",
            f"<h3>Astound Explorer</h3>"
            f"<p><b>Version:</b> {CURRENT_VERSION} (Streamlined Production Edition)<br>"
            f"<b>Engine:</b> Chromium WebEngine (64MB Ultra-Low-Bloat Profile)<br>"
            f"<b>Default Search:</b> Google + Real-Time Live Suggestions</p>"
            f"<p>A fast, lightweight, distraction-free desktop web browser built for speed and simplicity.</p>"
        )

    def setup_shortcuts(self):
        shortcuts = [
            ("Ctrl+T", lambda: self.add_new_tab()),
            ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
            ("Ctrl+L", lambda: (self.url_bar.setFocus(), self.url_bar.selectAll())),
            ("Ctrl+D", self.toggle_bookmark),
            ("Ctrl+H", lambda: self.hub_btn.showMenu()),
            ("Ctrl+=", lambda: self.change_zoom(0.1)),
            ("Ctrl+-", lambda: self.change_zoom(-0.1)),
            ("Ctrl+0", self.reset_zoom),
            ("F5", lambda: self.current_browser().reload()),
        ]
        for key, func in shortcuts:
            action = QAction(self)
            action.setShortcut(QKeySequence(key))
            action.triggered.connect(func)
            self.addAction(action)

    def apply_theme(self, theme_name):
        if theme_name == "dark":
            self.setStyleSheet("""
                QMainWindow { background-color: #161B22; }
                QToolBar {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #262C36, stop:1 #161B22);
                    border-bottom: 1px solid #30363D;
                    spacing: 6px; padding: 6px 10px;
                }
                QPushButton#NavBtn, QPushButton#AccentNavBtn {
                    background-color: #21262D; border: 1px solid #30363D; border-radius: 6px;
                    color: #E6EDF3; font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
                    font-size: 14px; font-weight: bold; padding: 0px; text-align: center;
                }
                QPushButton#NavBtn:hover, QPushButton#AccentNavBtn:hover {
                    background-color: #30363D; border-color: #58A6FF;
                }
                QPushButton#NavBtn:disabled { background: transparent; border-color: transparent; color: #484F58; }
                QPushButton#NavBtn::menu-indicator { image: none; width: 0px; }
                QWidget#UrlCapsule {
                    background-color: #0D1117; border: 1px solid #388BFD; border-radius: 16px;
                }
                QLabel#SecurityBadge { color: #3FB950; font-size: 12px; padding: 0px; }
                QLineEdit#AddressInput {
                    background: transparent; border: none; padding: 6px 4px;
                    font-family: 'Segoe UI', sans-serif; font-size: 13px; color: #F0F6FC;
                }
                QPushButton#InlineBtn {
                    background: transparent; border: none; border-radius: 13px;
                    color: #8B949E; font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
                    font-size: 14px; padding: 0px; text-align: center;
                }
                QPushButton#InlineBtn:hover { background-color: #21262D; color: #FFFFFF; }
                QPushButton#BookmarkItem {
                    background: transparent; border: 1px solid transparent; border-radius: 4px;
                    color: #C9D1D9; font-family: 'Segoe UI', sans-serif; font-size: 12px; padding: 4px 10px;
                }
                QPushButton#BookmarkItem:hover { background-color: #21262D; border-color: #30363D; }
                QTabBar::tab {
                    background: #0D1117; color: #8B949E; padding: 8px 16px;
                    border: 1px solid #30363D; border-bottom: none;
                    border-top-left-radius: 8px; border-top-right-radius: 8px;
                    margin-right: 3px; font-family: 'Segoe UI', sans-serif; font-size: 12px; min-width: 125px;
                }
                QTabBar::tab:selected { background: #262C36; color: #58A6FF; font-weight: 600; }
                QProgressBar { background: transparent; border: none; }
                QProgressBar::chunk { background-color: #58A6FF; }
                QMenu {
                    background-color: #161B22; color: #E6EDF3; border: 1px solid #30363D;
                    font-family: 'Segoe UI', sans-serif; font-size: 12px; padding: 5px;
                }
                QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
                QMenu::item:selected { background-color: #1F6FEB; color: #FFFFFF; }
                QStatusBar { background-color: #161B22; color: #8B949E; border-top: 1px solid #30363D; font-size: 11px; }
            """)
        elif theme_name == "royale":
            self.setStyleSheet("""
                QMainWindow { background-color: #ECE9D8; }
                QToolBar {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F9F8F4, stop:0.5 #ECE9D8, stop:1 #D8D2BD);
                    border-bottom: 1px solid #ACA899;
                    spacing: 6px; padding: 6px 10px;
                }
                QPushButton#NavBtn {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #E3DFCE);
                    border: 1px solid #003C74; border-radius: 4px;
                    color: #003399; font-family: 'Segoe UI Symbol', 'Tahoma', sans-serif;
                    font-size: 14px; font-weight: bold; padding: 0px; text-align: center;
                }
                QPushButton#NavBtn:hover {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFF6D5, stop:1 #F8C967);
                    border-color: #E59700;
                }
                QPushButton#NavBtn:disabled { background: #ECE9D8; border-color: #C9C5B5; color: #A19D8D; }
                QPushButton#AccentNavBtn {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #57C443, stop:0.5 #3C9D2E, stop:1 #2B7A1F);
                    border: 1px solid #1E5C14; border-radius: 4px;
                    color: #FFFFFF; font-family: 'Segoe UI Symbol', 'Tahoma', sans-serif;
                    font-size: 15px; font-weight: bold; padding: 0px; text-align: center;
                }
                QPushButton#AccentNavBtn:hover { background: #48B336; }
                QPushButton#NavBtn::menu-indicator { image: none; width: 0px; }
                QWidget#UrlCapsule {
                    background-color: #FFFFFF; border: 2px solid #7F9DB9; border-radius: 4px;
                }
                QLabel#SecurityBadge { color: #2B7A1F; font-size: 12px; padding: 0px; }
                QLineEdit#AddressInput {
                    background: transparent; border: none; padding: 5px 4px;
                    font-family: 'Tahoma', 'Segoe UI', sans-serif; font-size: 13px; color: #000000;
                }
                QPushButton#InlineBtn {
                    background: transparent; border: none; border-radius: 3px;
                    color: #003399; font-family: 'Segoe UI Symbol', 'Tahoma', sans-serif;
                    font-size: 14px; padding: 0px; text-align: center;
                }
                QPushButton#InlineBtn:hover { background-color: #DCE8FA; }
                QPushButton#BookmarkItem {
                    background: transparent; border: 1px solid transparent; border-radius: 3px;
                    color: #000000; font-family: 'Tahoma', 'Segoe UI', sans-serif; font-size: 12px; padding: 4px 10px;
                }
                QPushButton#BookmarkItem:hover { background-color: #316AC5; color: #FFFFFF; }
                QTabBar::tab {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3D95FF, stop:0.2 #0054E3, stop:1 #003DDC);
                    color: #FFFFFF; padding: 8px 16px;
                    border: 1px solid #002D96; border-bottom: none;
                    border-top-left-radius: 6px; border-top-right-radius: 6px;
                    margin-right: 3px; font-family: 'Tahoma', 'Segoe UI', sans-serif; font-size: 12px; min-width: 125px;
                }
                QTabBar::tab:selected {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F9F8F4);
                    color: #003399; font-weight: bold;
                }
                QProgressBar { background: transparent; border: none; }
                QProgressBar::chunk { background-color: #3C9D2E; }
                QMenu {
                    background-color: #FFFFFF; color: #000000; border: 1px solid #ACA899;
                    font-family: 'Tahoma', 'Segoe UI', sans-serif; font-size: 12px; padding: 4px;
                }
                QMenu::item { padding: 6px 24px 6px 12px; }
                QMenu::item:selected { background-color: #316AC5; color: #FFFFFF; }
                QStatusBar { background-color: #ECE9D8; color: #000000; border-top: 1px solid #ACA899; font-size: 11px; }
            """)

        else:
            # Crystal Glass Gloss Theme
            self.setStyleSheet("""
                QMainWindow { background-color: #D9E8F7; }
                QToolBar {
                    background: qlineargradient(
                        x1:0, y1:0, x2:0, y2:1,
                        stop:0 rgba(255, 255, 255, 245),
                        stop:0.48 rgba(232, 243, 254, 240),
                        stop:0.52 rgba(208, 228, 248, 240),
                        stop:1 rgba(226, 240, 253, 245)
                    );
                    border-bottom: 1px solid #8EB4D9;
                    spacing: 6px; padding: 6px 10px;
                }
                QPushButton#NavBtn, QPushButton#AccentNavBtn {
                    background: qlineargradient(
                        x1:0, y1:0, x2:0, y2:1,
                        stop:0 rgba(255, 255, 255, 235),
                        stop:0.5 rgba(229, 242, 255, 210),
                        stop:1 rgba(196, 223, 248, 220)
                    );
                    border: 1px solid #7FA8CF; border-radius: 16px;
                    color: #0E3D66; font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
                    font-size: 14px; font-weight: bold; padding: 0px; text-align: center;
                }
                QPushButton#NavBtn:hover, QPushButton#AccentNavBtn:hover {
                    background: qlineargradient(
                        x1:0, y1:0, x2:0, y2:1,
                        stop:0 #FFFFFF, stop:0.5 #D9EEFF, stop:1 #A8D5FA
                    );
                    border: 1px solid #2A7DE1;
                }
                QPushButton#NavBtn:disabled {
                    background: rgba(255, 255, 255, 90); border-color: #B8CEE3; color: #8FA8C0;
                }
                QPushButton#NavBtn::menu-indicator { image: none; width: 0px; }
                QWidget#UrlCapsule {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F6FAFF, stop:0.25 #FFFFFF, stop:1 #FFFFFF);
                    border: 1px solid #6E9EC9; border-radius: 16px;
                }
                QLabel#SecurityBadge { color: #1E7E34; font-size: 12px; padding: 0px; }
                QLineEdit#AddressInput {
                    background: transparent; border: none; padding: 6px 4px;
                    font-family: 'Segoe UI', sans-serif; font-size: 13px; color: #102538;
                    selection-background-color: #1979CA;
                }
                QPushButton#InlineBtn {
                    background: transparent; border: none; border-radius: 13px;
                    color: #24527A; font-family: 'Segoe UI Symbol', 'Segoe UI', sans-serif;
                    font-size: 14px; padding: 0px; text-align: center;
                }
                QPushButton#InlineBtn:hover { background-color: rgba(168, 213, 250, 140); color: #004E92; }
                QPushButton#BookmarkItem {
                    background: transparent; border: 1px solid transparent; border-radius: 4px;
                    color: #133654; font-family: 'Segoe UI', sans-serif; font-size: 12px; padding: 4px 10px;
                }
                QPushButton#BookmarkItem:hover {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #C7E2FA);
                    border: 1px solid #7FA8CF;
                }
                QTabBar::tab {
                    background: qlineargradient(
                        x1:0, y1:0, x2:0, y2:1,
                        stop:0 rgba(240, 248, 255, 210), stop:1 rgba(193, 218, 242, 210)
                    );
                    color: #1D4366; padding: 8px 16px;
                    border: 1px solid #8EB4D9; border-bottom: none;
                    border-top-left-radius: 8px; border-top-right-radius: 8px;
                    margin-right: 3px; font-family: 'Segoe UI', sans-serif; font-size: 12px; min-width: 125px;
                }
                QTabBar::tab:selected {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F4F9FE);
                    color: #00529B; font-weight: 600;
                }
                QProgressBar { background: transparent; border: none; }
                QProgressBar::chunk { background-color: #1A8CFF; }
                QMenu {
                    background-color: rgba(252, 254, 255, 250); color: #102538; border: 1px solid #7FA8CF;
                    font-family: 'Segoe UI', sans-serif; font-size: 12px; padding: 5px;
                }
                QMenu::item { padding: 6px 24px 6px 12px; border-radius: 4px; }
                QMenu::item:selected { background-color: #1979CA; color: #FFFFFF; }
                QStatusBar {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #E4F0FC, stop:1 #C7DEF5);
                    color: #1A3C5B; border-top: 1px solid #8EB4D9; font-size: 11px;
                }
            """)

    def current_browser(self):
        return self.tabs.currentWidget()

    def add_new_tab(self, qurl=None, label="New Tab"):
        if qurl is None:
            qurl = QUrl(GOOGLE_HOME)
        browser = AstoundTab(self)
        browser.setUrl(qurl)
        index = self.tabs.addTab(browser, label)
        self.tabs.setCurrentIndex(index)
        return browser

    def close_tab(self, index):
        if self.tabs.count() > 1:
            widget = self.tabs.widget(index)
            widget.deleteLater()
            self.tabs.removeTab(index)
        else:
            self.close()

    def current_tab_changed(self, index):
        browser = self.current_browser()
        if browser:
            self.on_url_changed(browser.url(), browser)
            self.update_nav_buttons()
            self.zoom_label.setText(f"{int(round(browser.zoomFactor() * 100))}%")

    def navigate_home(self):
        self.current_browser().setUrl(QUrl(GOOGLE_HOME))

    def navigate_to_url(self):
        text = self.url_bar.text().strip()
        if not text:
            return
        if "." in text and " " not in text:
            if not text.startswith(("http://", "https://")):
                text = "https://" + text
            url = QUrl(text)
        else:
            encoded = urllib.parse.quote(text)
            base = "https://google.com"
            url = QUrl(f"{base}?q={encoded}")
        self.current_browser().setUrl(url)

    def on_url_changed(self, qurl, browser=None):
        if browser != self.current_browser():
            return
        url_str = qurl.toString()
        self.url_bar.setText(url_str)
        self.url_bar.setCursorPosition(0)
        self.security_badge.setText("🔒" if url_str.startswith("https://") else "🌐")
        self.update_star_icon(url_str)
        self.update_nav_buttons()

    def on_title_changed(self, title, browser):
        index = self.tabs.indexOf(browser)
        if index != -1:
            short_title = (title[:22] + "...") if len(title) > 22 else title
            self.tabs.setTabText(index, short_title or "Loading...")

    def update_progress(self, progress, browser):
        if browser != self.current_browser():
            return
        if progress < 100:
            self.is_loading = True
            self.reload_btn.setText("✕")
            self.progress_bar.show()
            self.progress_bar.setValue(progress)
            self.status.showMessage(f"Loading... {progress}%")
        else:
            self.is_loading = False
            self.reload_btn.setText("↻")
            self.progress_bar.hide()
            self.status.showMessage("Done")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("Astound Explorer")
    window = AstoundExplorer()
    window.show()
    sys.exit(app.exec())

