import os
import re
import sys
from pathlib import Path
import tempfile
import subprocess
from pyqtgraph.Qt import QtCore
from PyQt5.QtWidgets import QMessageBox
import requests
import webbrowser


def get_version():
    try:
        if hasattr(sys, "_MEIPASS"):
            base = Path(sys._MEIPASS)
        elif getattr(sys, "frozen", False):
            base = Path(sys.executable).resolve().parent
        else:
            base = Path(__file__).resolve().parent
        version_file = base / "VERSION.txt"
        if version_file.exists():
            return version_file.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return "v1.1.2"


CURRENT_VERSION = get_version()
print(f"RATS version: {CURRENT_VERSION}")
GITHUB_REPO = "Theserich/RATS"

def _parse_version(v):
    v = (v or "").strip().lstrip("vV")
    v = re.split(r"[-+]", v, maxsplit=1)[0]  # drop pre-release/build metadata
    parts = []
    for piece in v.split("."):
        m = re.match(r"\d+", piece)
        parts.append(int(m.group()) if m else 0)
    return tuple(parts) or (0,)


def _is_newer(latest, current):
    """True only if `latest` is strictly greater than `current` (real numeric
    comparison, not a naive string inequality)."""
    a, b = _parse_version(latest), _parse_version(current)
    length = max(len(a), len(b))
    a = a + (0,) * (length - len(a))
    b = b + (0,) * (length - len(b))
    return a > b


class UpdateCheckerThread(QtCore.QThread):
    # now also emits the asset download URL, not just the release page URL
    update_available = QtCore.pyqtSignal(str, str, str)  # version, release_url, asset_url

    def run(self):
        try:
            url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
            headers = {"Accept": "application/vnd.github.v3+json", "User-Agent": "RATS-App"}
            res = requests.get(url, headers=headers, timeout=5)
            if res.status_code == 200:
                data = res.json()
                latest_tag = data.get("tag_name")
                release_url = data.get("html_url")
                if latest_tag and _is_newer(latest_tag, CURRENT_VERSION):
                    asset_url = None
                    for asset in data.get("assets", []):
                        name = asset.get("name", "")
                        if name.lower().endswith(".exe"):  # your installer
                            asset_url = asset.get("browser_download_url")
                            break
                    if asset_url:
                        self.update_available.emit(latest_tag, release_url, asset_url)
        except Exception:
            pass


class DownloadInstallerThread(QtCore.QThread):
    finished_ok = QtCore.pyqtSignal(str)   # path to downloaded installer
    failed = QtCore.pyqtSignal(str)

    def __init__(self, asset_url, parent=None):
        super().__init__(parent)
        self.asset_url = asset_url

    def run(self):
        try:
            resp = requests.get(self.asset_url, stream=True, timeout=30)
            resp.raise_for_status()
            fd, path = tempfile.mkstemp(suffix=".exe", prefix="RATS_update_")
            with os.fdopen(fd, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
            self.finished_ok.emit(path)
        except Exception as e:
            self.failed.emit(str(e))


def prompt_for_update(version, release_url, asset_url, app):
    # This must run on the main/GUI thread. It's only safe to call this
    # directly if the connection to update_available used Qt.QueuedConnection
    # (see RATS.py) — otherwise it executes on the worker thread and crashes.
    msg = QMessageBox()
    msg.setIcon(QMessageBox.Information)
    msg.setWindowTitle("Update Available")
    msg.setText(f"A new version ({version}) of RATS is available.")
    msg.setInformativeText("Download and install now? The app will restart.")
    msg.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    if msg.exec_() != QMessageBox.Yes:
        return

    progress = QMessageBox()
    progress.setWindowTitle("Updating")
    progress.setText("Downloading update...")
    progress.setStandardButtons(QMessageBox.NoButton)
    progress.show()
    app.processEvents()

    dl_thread = DownloadInstallerThread(asset_url, app)

    def on_done(installer_path):
        progress.close()
        # Silent install flags — adjust to your installer type:
        # Inno Setup:
        args = [installer_path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]
        # NSIS would instead be: [installer_path, "/S"]
        subprocess.Popen(args, close_fds=True)
        app.quit()

    def on_fail(err):
        progress.close()
        QMessageBox.warning(None, "Update Failed", f"Could not download update:\n{err}\n\nOpening download page instead.")
        webbrowser.open(release_url)

    dl_thread.finished_ok.connect(on_done)
    dl_thread.failed.connect(on_fail)
    dl_thread.start()
    # keep a reference so it isn't garbage-collected mid-download
    app._rats_updater_thread = dl_thread