import sys
import os
import shutil
import subprocess
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QStackedWidget, QLineEdit,
    QCheckBox, QProgressBar, QTextEdit, QFileDialog, QMessageBox
)


def resource_path(relative_path):
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


class AstoundInstaller(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Astound Explorer Setup")
        self.setFixedSize(560, 400)

        default_dir = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "AstoundExplorer")

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header Banner
        header = QWidget()
        header.setObjectName("HeaderBanner")
        header.setFixedHeight(74)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(20, 12, 20, 12)

        self.header_title = QLabel("Astound Explorer Setup")
        self.header_title.setObjectName("HeaderTitle")
        self.header_sub = QLabel("Fast, streamlined, zero-bloat Chromium browsing for Windows 11")
        self.header_sub.setObjectName("HeaderSub")
        header_layout.addWidget(self.header_title)
        header_layout.addWidget(self.header_sub)
        main_layout.addWidget(header)

        # Wizard Pages
        self.pages = QStackedWidget()
        main_layout.addWidget(self.pages)

        # Page 0: Welcome
        p0 = QWidget()
        p0_lay = QVBoxLayout(p0)
        p0_lay.setContentsMargins(24, 20, 24, 20)
        p0_lay.addWidget(QLabel("<h3>Welcome to the Astound Explorer Setup Wizard</h3>"))
        p0_lay.addWidget(QLabel(
            "This wizard will install <b>Astound Explorer</b> on your computer.<br><br>"
            "• Powered by Chromium WebEngine with a 64MB low-bloat memory profile<br>"
            "• Includes Google Live Search, Favourites, History, and Download Manager<br>"
            "• Features Crystal Glass, Retro Royale Blue, and Midnight Dark themes<br><br>"
            "Click <b>Next</b> to continue."
        ))
        p0_lay.addStretch()
        self.pages.addWidget(p0)

        # Page 1: License & Options
        p1 = QWidget()
        p1_lay = QVBoxLayout(p1)
        p1_lay.setContentsMargins(24, 16, 24, 16)
        p1_lay.addWidget(QLabel("<b>License & Installation Folder</b>"))

        terms = QTextEdit()
        terms.setReadOnly(True)
        terms.setMaximumHeight(110)
        terms.setText(
            "ASTOUND EXPLORER END USER LICENSE\n\n"
            "Astound Explorer is provided free of charge for personal and daily productivity use on Windows. "
            "All browsing history, bookmarks, and preferences remain stored locally on your machine."
        )
        p1_lay.addWidget(terms)

        path_row = QHBoxLayout()
        self.path_input = QLineEdit(default_dir)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self.browse_folder)
        path_row.addWidget(self.path_input)
        path_row.addWidget(browse_btn)
        p1_lay.addLayout(path_row)

        self.desktop_cb = QCheckBox("Create a Desktop shortcut")
        self.desktop_cb.setChecked(True)
        self.startmenu_cb = QCheckBox("Create a Start Menu shortcut")
        self.startmenu_cb.setChecked(True)
        p1_lay.addWidget(self.desktop_cb)
        p1_lay.addWidget(self.startmenu_cb)
        self.pages.addWidget(p1)


        # Page 2: Installing Progress
        p2 = QWidget()
        p2_lay = QVBoxLayout(p2)
        p2_lay.setContentsMargins(24, 24, 24, 24)
        self.status_lbl = QLabel("Preparing installation...")
        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        p2_lay.addWidget(self.status_lbl)
        p2_lay.addWidget(self.prog)
        p2_lay.addStretch()
        self.pages.addWidget(p2)

        # Page 3: Finish
        p3 = QWidget()
        p3_lay = QVBoxLayout(p3)
        p3_lay.setContentsMargins(24, 24, 24, 24)
        p3_lay.addWidget(QLabel("<h3>Astound Explorer has been installed!</h3>"))
        p3_lay.addWidget(QLabel("You can now launch Astound Explorer from your Desktop or Start Menu."))
        self.launch_cb = QCheckBox("Launch Astound Explorer now")
        self.launch_cb.setChecked(True)
        p3_lay.addWidget(self.launch_cb)
        p3_lay.addStretch()
        self.pages.addWidget(p3)

        # Bottom Navigation Bar
        footer = QWidget()
        footer.setObjectName("FooterBar")
        footer_lay = QHBoxLayout(footer)
        footer_lay.setContentsMargins(16, 10, 16, 10)
        footer_lay.addStretch()

        self.back_btn = QPushButton("< Back")
        self.back_btn.setEnabled(False)
        self.back_btn.clicked.connect(self.go_back)

        self.next_btn = QPushButton("Next >")
        self.next_btn.clicked.connect(self.go_next)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.close)

        footer_lay.addWidget(self.back_btn)
        footer_lay.addWidget(self.next_btn)
        footer_lay.addWidget(self.cancel_btn)
        main_layout.addWidget(footer)

        self.apply_styles()

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Select Installation Folder", self.path_input.text())
        if folder:
            self.path_input.setText(os.path.join(folder, "AstoundExplorer"))

    def go_back(self):
        idx = self.pages.currentIndex()
        if idx == 1:
            self.pages.setCurrentIndex(0)
            self.back_btn.setEnabled(False)
            self.next_btn.setText("Next >")

    def go_next(self):
        idx = self.pages.currentIndex()
        if idx == 0:
            self.pages.setCurrentIndex(1)
            self.back_btn.setEnabled(True)
            self.next_btn.setText("Install")
        elif idx == 1:
            self.pages.setCurrentIndex(2)
            self.back_btn.setEnabled(False)
            self.next_btn.setEnabled(False)
            self.cancel_btn.setEnabled(False)
            QTimer.singleShot(200, self.run_installation)
        elif idx == 3:
            if self.launch_cb.isChecked():
                exe_path = os.path.join(self.path_input.text(), "AstoundExplorer.exe")
                if os.path.exists(exe_path):
                    subprocess.Popen([exe_path], close_fds=True)
            self.close()

    def create_shortcut(self, target_exe, shortcut_path):
        ps_script = (
            f'$ws = New-Object -ComObject WScript.Shell; '
            f'$s = $ws.CreateShortcut("{shortcut_path}"); '
            f'$s.TargetPath = "{target_exe}"; '
            f'$s.WorkingDirectory = "{os.path.dirname(target_exe)}"; '
            f'$s.Save()'
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], creationflags=0x08000000)

    def run_installation(self):
        try:
            dest_dir = self.path_input.text().strip()
            os.makedirs(dest_dir, exist_ok=True)
            self.status_lbl.setText("Copying Astound Explorer executable...")
            self.prog.setValue(45)
            QApplication.processEvents()

            bundled_exe = resource_path("AstoundExplorer.exe")
            dest_exe = os.path.join(dest_dir, "AstoundExplorer.exe")
            shutil.copy2(bundled_exe, dest_exe)

            self.status_lbl.setText("Creating Windows shortcuts...")
            self.prog.setValue(80)
            QApplication.processEvents()

            if self.desktop_cb.isChecked():
                desktop = os.path.join(os.path.expanduser("~"), "Desktop")
                if not os.path.exists(desktop):
                    desktop = os.path.join(os.path.expanduser("~"), "OneDrive", "Desktop")
                if os.path.exists(desktop):
                    self.create_shortcut(dest_exe, os.path.join(desktop, "Astound Explorer.lnk"))

            if self.startmenu_cb.isChecked():
                start_menu = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
                if os.path.exists(start_menu):
                    self.create_shortcut(dest_exe, os.path.join(start_menu, "Astound Explorer.lnk"))

            self.prog.setValue(100)
            self.status_lbl.setText("Installation complete!")
            self.pages.setCurrentIndex(3)
            self.next_btn.setText("Finish")
            self.next_btn.setEnabled(True)
        except Exception as e:
            QMessageBox.critical(self, "Installation Error", f"Failed to install:\n{e}")
            self.close()

    def apply_styles(self):
        self.setStyleSheet("""
            QWidget { font-family: 'Segoe UI', sans-serif; font-size: 13px; color: #1C2833; }
            QWidget#HeaderBanner {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00529B, stop:1 #1A8CFF);
                border-bottom: 1px solid #003D73;
            }
            QLabel#HeaderTitle { color: #FFFFFF; font-size: 18px; font-weight: bold; }
            QLabel#HeaderSub { color: #DCEEFF; font-size: 12px; }
            QWidget#FooterBar { background-color: #E6EEF6; border-top: 1px solid #C5D3E0; }
            QPushButton {
                background-color: #FFFFFF; border: 1px solid #8EB4D9; border-radius: 4px;
                padding: 6px 18px; min-width: 75px;
            }
            QPushButton:hover { background-color: #D9EEFF; border-color: #0078D7; }
            QPushButton:disabled { color: #9EB2C5; border-color: #CFDCE8; }
        """)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    wizard = AstoundInstaller()
    wizard.show()
    sys.exit(app.exec())


