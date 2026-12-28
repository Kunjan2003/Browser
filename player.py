"""The built-in video player: quality, speed, pop-out, full screen and download."""
import json
import threading
from pathlib import Path

import shiboken6
from PySide6.QtCore import QObject, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMenu, QPushButton, QSlider, QStyle, QVBoxLayout, QWidget,
)

import jobs
import media
from widgets import icon

State = QWebEngineDownloadRequest.DownloadState
STYLE = """
QWidget#player {background:#000} QWidget#controls {background:#141a17} QWidget#player QLabel {color:#f0f4f2}
QWidget#player QPushButton {background:transparent;border:0;border-radius:8px;color:#f0f4f2;padding:7px 10px}
QWidget#player QPushButton:hover {background:#2b3631} QWidget#player QPushButton:disabled {color:#6d7a74}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#3a4741} QSlider::sub-page:horizontal {background:#4cc38a;border-radius:2px}
QSlider::handle:horizontal {width:14px;height:14px;margin:-5px 0;border-radius:7px;background:#fff}
"""


def clock(ms):
    seconds = max(0, ms) // 1000
    return (f"{seconds // 3600}:{seconds // 60 % 60:02}" if seconds >= 3600 else str(seconds // 60)) + f":{seconds % 60:02}"


class Seek(QSlider):
    """A slider that jumps to where it is clicked."""
    def mousePressEvent(self, event):
        value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(event.position().x()), self.width())
        self.setValue(value)
        self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class SaveJob(QObject):
    """A running video download, with the same interface as the web engine's own downloads."""
    receivedBytesChanged = Signal()
    stateChanged = Signal(object)

    def __init__(self, owner, address, kind, path):
        super().__init__(owner)
        self.now, self.done, self.total, self.problem, self.stop = State.DownloadInProgress, 0, 0, "", threading.Event()
        self.result = None
        threading.Thread(target=self.work, args=(address, kind, path), daemon=True).start()
        # The worker only sets values; this timer announces them on the interface thread.
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.look)
        self.timer.start()

    def work(self, address, kind, path):
        def report(done, total):
            self.done, self.total = done, total
        try:
            self.result = State.DownloadCompleted if media.save(address, kind, path, report, self.stop.is_set) else State.DownloadCancelled
        except Exception as error:  # shown in the downloads window
            self.problem, self.result = str(error)[:200], State.DownloadInterrupted

    def look(self):
        self.receivedBytesChanged.emit()
        if self.result is not None:
            self.now = self.result
            self.timer.stop()
            self.stateChanged.emit(self.now)

    def cancel(self):
        self.stop.set()

    def state(self):
        return self.now

    def receivedBytes(self):
        return self.done

    def totalBytes(self):
        return self.total

    def interruptReasonString(self):
        return self.problem


class Player(QWidget):
    def __init__(self, browser, popped=False):
        if popped:
            super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint, objectName="player")
            self.resize(640, 460)
        else:
            super().__init__(browser.shell, objectName="player")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(STYLE)
        self.browser, self.view, self.video, self.quality = browser, None, None, None
        self.resume, self.popped = 0, popped
        self.screen_area = QVideoWidget()
        self.sound = QAudioOutput(self)
        self.sound.setVolume(browser.pref("volume", 80) / 100)
        self.engine = QMediaPlayer(self)
        self.engine.setAudioOutput(self.sound)
        self.engine.setVideoOutput(self.screen_area)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        def button(row, text, tip, action, picture=None):
            made = QPushButton(text)
            if picture:
                made.setIcon(icon(picture, "#f0f4f2"))
                made.setIconSize(QSize(22, 22))
            made.setToolTip(tip)
            made.setAccessibleName(tip)
            made.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            made.clicked.connect(lambda: action())
            row.addWidget(made)
            return made

        self.top = QWidget(objectName="controls")
        row = QHBoxLayout(self.top)
        button(row, "Back to page", "Close the player (Esc)", self.close_player, "back")
        self.name = QLabel()
        self.name.setTextFormat(Qt.TextFormat.PlainText)
        self.name.setMinimumWidth(40)
        row.addWidget(self.name, 1)
        self.pop_button = button(row, "Pop in" if popped else "Pop out", "Keep the video on top of other windows", self.toggle_pop)
        layout.addWidget(self.top)
        layout.addWidget(self.screen_area, 1)
        self.message = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setContentsMargins(12, 8, 12, 8)
        self.message.hide()
        layout.addWidget(self.message)
        self.bottom = QWidget(objectName="controls")
        rows = QVBoxLayout(self.bottom)
        rows.setContentsMargins(12, 8, 12, 8)
        self.seek = Seek(Qt.Orientation.Horizontal)
        self.seek.setAccessibleName("Position")
        self.seek.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.seek.sliderMoved.connect(self.engine.setPosition)
        rows.addWidget(self.seek)
        row = QHBoxLayout()
        rows.addLayout(row)
        self.play_button = button(row, "", "Play or pause (Space)", self.toggle_play, "pause")
        button(row, "−10 s", "Back 10 seconds (Left)", lambda: self.jump(-10))
        button(row, "+10 s", "Forward 10 seconds (Right)", lambda: self.jump(10))
        self.time = QLabel("0:00")
        row.addWidget(self.time)
        row.addStretch(1)
        self.mute_button = button(row, "", "Mute (M)", self.toggle_mute, "sound")
        self.volume = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100, value=browser.pref("volume", 80))
        self.volume.setFixedWidth(90)
        self.volume.setAccessibleName("Volume")
        self.volume.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.volume.valueChanged.connect(lambda value: self.sound.setVolume(value / 100))
        self.volume.sliderReleased.connect(lambda: browser.journal.set_setting("volume", self.volume.value()))
        row.addWidget(self.volume)
        self.speed_button = button(row, "1×", "Speed", self.speed_menu)
        self.quality_button = button(row, "Quality", "Quality", self.quality_menu)
        self.save_button = button(row, "Download", "Download this video", self.save_menu, "download")
        self.full_button = button(row, "", "Full screen (F)", self.toggle_full, "full")
        layout.addWidget(self.bottom)
        self.engine.positionChanged.connect(self.moved)
        self.engine.durationChanged.connect(lambda length: self.seek.setRange(0, length))
        self.engine.playbackStateChanged.connect(self.changed)
        self.engine.mediaStatusChanged.connect(self.status)
        self.engine.errorOccurred.connect(self.failed)

    # Opening and closing

    def open(self, view, video, at=0, quality=None):
        self.view, self.video = view, video
        self.name.setText(video.title)
        self.setWindowTitle(video.title)
        self.save_button.setEnabled(video.can_save)
        self.save_button.setToolTip("Download this video" if video.can_save else
                                    "Live video cannot be downloaded" if video.live else "This video is encrypted, so it can only be watched")
        self.quality_button.setEnabled(len(video.qualities) > 1)
        self.choose(quality or video.best(self.browser.pref("video_height", 1080)), at)
        self.setFocus()

    def choose(self, quality, at=None):
        """Start one quality, carrying on from the same moment."""
        self.resume = self.engine.position() if at is None else at
        self.quality = quality
        self.quality_button.setText(quality.label)
        self.message.hide()
        self.engine.setSource(QUrl(quality.play))
        self.engine.play()

    def close_player(self):
        view, self.view = self.view, None
        self.engine.stop()
        self.engine.setSource(QUrl())
        self.browser.player_closed(view)
        self.video = None

    def closeEvent(self, event):  # the pop-out window's own close button
        event.ignore()
        if self.view is not None:
            self.close_player()

    # Playback

    def status(self, status):
        kinds = QMediaPlayer.MediaStatus
        if status in (kinds.LoadedMedia, kinds.BufferedMedia) and self.resume > 1000 and self.engine.isSeekable():
            at, self.resume = self.resume, 0
            self.engine.setPosition(at)
        if status in (kinds.LoadingMedia, kinds.StalledMedia, kinds.BufferingMedia):
            self.name.setText(self.video.title + "  ·  loading…" if self.video else "")
        elif self.video:
            self.name.setText(self.video.title + ("  ·  live" if self.video.live else ""))

    def failed(self, _, text):
        self.message.setText(f"This video could not be played here. {text}\nPress “Back to page” to use the site's own player.")
        self.message.show()

    def moved(self, position):
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.time.setText(clock(position) + ("" if self.video and self.video.live else " / " + clock(self.engine.duration())))

    def changed(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(icon("pause" if playing else "play", "#f0f4f2"))

    def toggle_play(self):
        self.engine.pause() if self.engine.playbackState() == QMediaPlayer.PlaybackState.PlayingState else self.engine.play()

    def jump(self, seconds):
        self.engine.setPosition(max(0, min(self.engine.duration(), self.engine.position() + seconds * 1000)))

    def toggle_mute(self):
        self.sound.setMuted(not self.sound.isMuted())
        self.mute_button.setIcon(icon("mute" if self.sound.isMuted() else "sound", "#f0f4f2"))

    def keyPressEvent(self, event):
        key = Qt.Key
        action = {key.Key_Space: self.toggle_play, key.Key_K: self.toggle_play, key.Key_Left: lambda: self.jump(-10),
                  key.Key_Right: lambda: self.jump(10), key.Key_F: self.toggle_full, key.Key_M: self.toggle_mute,
                  key.Key_Up: lambda: self.volume.setValue(self.volume.value() + 5),
                  key.Key_Down: lambda: self.volume.setValue(self.volume.value() - 5), key.Key_Escape: self.escape}.get(event.key())
        action() if action else super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, _):
        self.toggle_full()

    # Menus

    def menu_at(self, button, menu):
        spot = button.mapToGlobal(button.rect().topRight())
        spot.setX(spot.x() - menu.sizeHint().width())
        spot.setY(spot.y() - menu.sizeHint().height())
        menu.exec(spot)

    def speed_menu(self):
        menu = QMenu(self)
        for speed in (0.5, 0.75, 1, 1.25, 1.5, 1.75, 2):
            action = menu.addAction(f"{speed}×", lambda chosen=speed: self.set_speed(chosen))
            action.setCheckable(True)
            action.setChecked(abs(self.engine.playbackRate() - speed) < 0.01)
        self.menu_at(self.speed_button, menu)

    def set_speed(self, speed):
        self.engine.setPlaybackRate(speed)
        self.speed_button.setText(f"{speed:g}×")

    def quality_menu(self):
        menu = QMenu(self)
        for quality in self.video.qualities:
            action = menu.addAction(quality.label, lambda chosen=quality: self.pick(chosen))
            action.setCheckable(True)
            action.setChecked(quality is self.quality)
        self.menu_at(self.quality_button, menu)

    def pick(self, quality):
        if quality.height:
            self.browser.journal.set_setting("video_height", quality.height)
        self.choose(quality)

    def save_menu(self):
        menu = QMenu(self)
        menu.addAction("Save only videos you have the right to keep").setEnabled(False)
        menu.addSeparator()
        for quality in self.video.qualities:
            menu.addAction("Download " + quality.label, lambda chosen=quality: self.save(chosen))
        self.menu_at(self.save_button, menu)

    def save(self, quality):
        ending = ".mp4"
        if self.video.kind == "file":
            source = Path(media.urlsplit(media.base64.urlsafe_b64decode(quality.play.split("/")[-2]).decode()).path).suffix.lower()
            ending = source if source in media.FILES else ".mp4"
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        label = f" {quality.label}" if quality.height else ""
        path, _ = QFileDialog.getSaveFileName(self, "Download video", str(Path(folder) / media.file_name(self.video.title + label, ending)))
        if path:
            job = SaveJob(self.browser, quality.play, self.video.kind, path)
            self.browser.downloads.add(job, Path(path))
            self.browser.statusBar().showMessage(f"Downloading {Path(path).name}. Press Ctrl+J to see progress.")
            return job

    # Window

    def toggle_pop(self):
        self.leave_full()
        self.browser.swap_player(not self.popped)

    def retire(self):
        """Stop for good. A live video surface must never move between windows: that can crash on Windows."""
        self.engine.stop()
        self.engine.setSource(QUrl())
        self.engine.setVideoOutput(None)
        self.view = None
        self.hide()
        self.deleteLater()

    def is_full(self):
        return self.isFullScreen() if self.popped else self.browser.isFullScreen()

    def toggle_full(self):
        full = not self.is_full()
        if self.popped:
            self.showFullScreen() if full else self.showNormal()
        else:
            self.browser.set_fullscreen(full)
            self.browser.place_player()
        self.top.setVisible(not full)

    def leave_full(self):
        if self.is_full():
            self.toggle_full()

    def escape(self):
        self.leave_full() if self.is_full() else self.close_player()


class VideoHost:
    """Mixed into the main window: notices videos and opens the player."""
    relay = None

    def setup_video(self):
        self.seen, self.player, self.own_page = [], None, set()
        self.cookies = media.Cookies(self.profile.cookieStore())
        self.blocker.found = self.media_found

    def media_found(self, page, url, kind, asker=""):
        if media.on_site(page.host()) or media.on_site(QUrl(url).host()):
            return
        entry = (page.toString().partition("#")[0], page.host(), kind, url, asker)
        if entry not in self.seen:
            self.seen = self.seen[-300:] + [entry]
            QTimer.singleShot(0, self, self.show_video_button)

    def videos_on(self, view):
        """What this tab's page asked for: an exact match, or the same site when the page changed its own address."""
        page = view.url().toString().partition("#")[0]
        return [item[2:] for item in self.seen if item[0] == page] or \
               [item[2:] for item in self.seen if item[1] and item[1] == view.url().host()][-6:]

    def show_video_button(self):
        self.video_button.setVisible(bool(self.view() and self.videos_on(self.view())))

    def video_event(self, page, text):
        """A page's video started or failed. Open it in our player when the user started it."""
        view = next((item for item in self.tabs.views if item.page() is page), None)
        if view is None or not self.pref("own_player", True) or id(view) in self.own_page or media.on_site(view.url().host()):
            return
        try:
            info = json.loads(text)
            info["sources"] = [(str(label), str(url)) for label, url in info["sources"]][:20]
            info["time"], info["length"] = float(info["time"]), float(info["length"])
        except (ValueError, KeyError, TypeError):
            return  # a page can imitate a frame's message
        if self.player and self.player.view is view:
            return
        started = info.get("gesture") and (info.get("failed") or not info.get("muted")) and info.get("wide") and not 0 < info["length"] < 15
        if started or info.get("alone"):
            self.open_video(view, info, quiet=True)

    def play_video(self):
        """The toolbar button: play whatever this page has."""
        view = self.view()
        if media.on_site(view.url().host()):
            self.statusBar().showMessage(f"{view.url().host()} allows its videos to play only in its own player.")
            return
        view.page().runJavaScript("""JSON.stringify((() => { const v = [...document.querySelectorAll("video")].sort((a, b) =>
            b.clientWidth * b.clientHeight - a.clientWidth * a.clientHeight)[0]; return v ? {time: v.currentTime || 0, sources: [v.currentSrc,
            ...[...v.querySelectorAll("source")].map(s => s.src)].filter(Boolean).map(u => ["", u])} : {time: 0, sources: []}; })())""", 0,
                                  lambda found: self.open_video(view, json.loads(found or '{"time":0,"sources":[]}')))

    def open_video(self, view, info, quiet=False):
        VideoHost.relay = VideoHost.relay or media.Relay()
        sources = [(str(label), url) for label, url in info["sources"] if url.startswith(("http://", "https://"))]
        seen, title, page = self.videos_on(view), view.title() or "Video", view.url()
        if not sources and not seen:
            if not quiet:
                self.statusBar().showMessage("No video was found on this page. Start it first, then try again.")
            return
        # A video inside a frame must be asked for on behalf of that frame's site.
        asker = info.get("page") or (seen[-1][2] if seen else "")
        framed = QUrl(asker).scheme() in ("http", "https") and QUrl(asker).host() != page.host()
        session = self.relay.add(media.Session(asker if framed else page.toString(), self.profile.httpUserAgent(), self.cookies))

        def ready(video, error):
            if view not in self.tabs.views or view.url() != page:
                return
            if error:
                if not quiet or isinstance(error, media.Protected):
                    self.statusBar().showMessage(str(error)[:200])
                return
            if self.player and self.player.view is not None:
                self.player.close_player()
            if self.player is None:
                self.dock_player(Player(self))
            view.in_player = True
            view.was_muted = view.page().isAudioMuted()
            view.page().runJavaScript("document.querySelectorAll('video,audio').forEach(v => v.pause())")
            view.page().setAudioMuted(True)  # also covers players inside frames
            self.player.open(view, video, int((info.get("time") or 0) * 1000))
            self.place_player()
        jobs.start(self, lambda: media.resolve(self.relay, session, title, [item[:2] for item in seen], sources), ready)

    def dock_player(self, player):
        self.player, layout = player, self.shell.layout()
        layout.insertWidget(layout.indexOf(self.split) + 1, player, 1)

    def swap_player(self, popped):
        """Carry on in a new player: a small window on top of others, or back inside the browser."""
        old = self.player
        view, video, quality, at, speed = old.view, old.video, old.quality, old.engine.position(), old.engine.playbackRate()
        old.retire()
        if popped:
            self.player = Player(self, popped=True)
        else:
            self.dock_player(Player(self))
        self.player.open(view, video, at, quality)
        self.player.set_speed(speed)
        if popped:
            self.player.show()
        self.place_player()

    def place_player(self):
        """Show the player in place of its own tab's page, and the page everywhere else."""
        if self.player is None:
            return
        here = self.player.view is not None and not self.player.popped and self.player.view is self.view()
        self.split.setVisible(not here)
        if not self.player.popped:
            self.player.setVisible(here)
            if here:
                self.player.setFocus()

    def player_closed(self, view):
        if view is not None and shiboken6.isValid(view):
            view.in_player = False
            view.page().setAudioMuted(getattr(view, "was_muted", False))
            self.own_page.add(id(view))  # the user chose the page's own player; keep to it until they leave the page
        if self.isFullScreen():
            self.set_fullscreen(False)
        self.player.top.show()
        if self.player.popped:
            self.player.retire()
            self.player = None
            return
        self.place_player()

    def left_page(self, view):
        """The tab moved to another page, or is closing."""
        self.own_page.discard(id(view))
        if self.player and self.player.view is view and not self.player.popped:
            self.player.close_player()
            self.own_page.discard(id(view))


def self_check(source, report):
    """Used by the build: prove that the packaged app can play and save a video."""
    from PySide6.QtMultimedia import QVideoSink
    from PySide6.QtWidgets import QApplication
    frames, sink, engine = [], QVideoSink(), QMediaPlayer()
    engine.setVideoSink(sink)
    sink.videoFrameChanged.connect(lambda frame: frames.append(frame.height()))
    engine.setSource(QUrl.fromLocalFile(source))
    engine.play()
    QTimer.singleShot(5000, QApplication.instance().quit)
    QApplication.exec()
    engine.stop()
    saved = media.remux(source, report + ".mp4", lambda *_: None, lambda: False)
    Path(report).write_text(json.dumps({"frames": len(frames), "height": frames[-1] if frames else 0, "saved": saved}))
