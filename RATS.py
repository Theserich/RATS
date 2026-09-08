import sys
import os
import atexit
import logging
import requests
import webbrowser
if sys.stderr is None:
    sys.stderr = open(os.devnull, 'w')
if sys.stdout is None:
    sys.stdout = open(os.devnull, 'w')
from sys import argv, exit
from PyQt5.QtWidgets import QApplication, QSplashScreen, QMessageBox
from Library.ProjectViewer.MainWindow import WidgetMain
from Library.versionControl import get_version, _is_newer
from pyqtgraph.Qt import QtCore
from PyQt5.QtGui import QIcon
from PyQt5.Qt import QPixmap, Qt
from pathlib import Path
import matplotlib
import faulthandler

matplotlib.use("Qt5Agg")
from Library.logging_setup import setupRootLoggerandHandler

faulthandler.enable()
CURRENT_VERSION = get_version()
print(f"RATS version: {CURRENT_VERSION}")
GITHUB_REPO = "Theserich/RATS"

import tempfile
import subprocess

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

if __name__ == '__main__':
    try:
        root_logger, qt_handler, file_handler = setupRootLoggerandHandler()
        QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_EnableHighDpiScaling, True)
        QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_UseHighDpiPixmaps, True)
        app = QApplication(argv)
        splash = QSplashScreen(QPixmap(str(Path('UIFiles/RATS_splash.png').resolve())))
        splash.show()
        splash.showMessage('Starting up', alignment=Qt.AlignBottom)
        app.processEvents()  # force the splash to paint before we do anything else
        # Now kick off the update checker (runs in background, won't block splash)
        update_thread = UpdateCheckerThread(app)
        update_thread.update_available.connect(lambda v, r, a: prompt_for_update(v, r, a, app))
        update_thread.start()
        widget = WidgetMain(Path('UIFiles/projectWindow.ui'), qt_handler)
        icon_path = Path("Ratimg.ico").resolve()
        app.setWindowIcon(QIcon(str(icon_path)))
        splash.finish(widget)
        widget.show()
        app.setStyle('Fusion')
        def _shutdown_logging_safely():
            try:
                atexit.unregister(logging.shutdown)
            except Exception:
                pass
            try:
                root_logger.removeHandler(qt_handler)
            except Exception:
                pass
            for handler in (qt_handler, file_handler):
                try:
                    handler.flush()
                except Exception:
                    pass
                try:
                    handler.close()
                except Exception:
                    pass
        app.aboutToQuit.connect(_shutdown_logging_safely)
        exit(app.exec_())
    except Exception as e:
        root_logger.error(f"An error occurred: {e}")
        import traceback
        traceback.print_exc()
        input("\nPress Enter to exit...")