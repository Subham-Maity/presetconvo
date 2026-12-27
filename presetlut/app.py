"""The PresetLUT window."""
import queue
import sys
import traceback
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThread, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSlider, QVBoxLayout,
                               QWidget)

from . import __version__, camera_raw
from .adjust import Adjust
from .formats import WRITERS, hald_level, safe_name, write_lut
from .looks import LOOKS, ROOT, open_look, reference_photos
from .lut import Lut
from .match import lut_from_pictures
from .media import PHOTOS, VIDEOS, Video, export_photo, open_photo

SAMPLES = ROOT / "samples"
STYLE = """
QWidget { background: #1c1d20; color: #e4e4e6; font-size: 13px; }
QPushButton { background: #2e3036; border: 1px solid #3c3f47; border-radius: 5px; padding: 7px 10px; }
QPushButton:hover { background: #383b43; } QPushButton:disabled { color: #6d6f76; background: #24252a; }
QPushButton#main { background: #c4702b; border: none; color: white; font-weight: 600; }
QPushButton#main:hover { background: #d67f38; } QPushButton#main:disabled { background: #4a3a2e; color: #94877c; }
QPushButton:checked { background: #4a4d57; }
QLabel#head { color: #d99a63; font-weight: 600; padding-top: 6px; } QLabel#dim { color: #9a9ca4; }
QComboBox { background: #2e3036; border: 1px solid #3c3f47; border-radius: 5px; padding: 5px 8px; }
QScrollArea { border: none; }
"""


def filters(label, extensions):
    return f"{label} ({' '.join('*' + e for e in sorted(extensions))})"


def to_qimage(image):
    data = image.tobytes()
    return QImage(data, image.width, image.height, image.width * 3, QImage.Format_RGB888).copy()


class Preview(QWidget):
    """Original and result, either under one draggable divider or next to each other."""
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.before = self.after = self.target = None
        self.side_by_side, self.split = False, 0.5
        self.setMinimumSize(560, 380)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

    def fit(self, image, area):
        s = min(area.width() / image.width(), area.height() / image.height())
        w, h = image.width() * s, image.height() * s
        return QRectF(area.x() + (area.width() - w) / 2, area.y() + (area.height() - h) / 2, w, h)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#121315"))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.before:
            return
        panes = [("Original", self.before), ("Result", self.after)]
        if self.target:
            panes.append(("Look to match", self.target))
        if self.side_by_side or self.target:
            n = len(panes)
            # the number of columns that shows the pictures largest
            columns = max(range(1, n + 1), key=lambda c: self.fit(
                self.before, QRectF(0, 0, self.width() / c, self.height() / -(-n // c))).width())
            w, h = self.width() / columns, self.height() / -(-n // columns)
            for i, (name, image) in enumerate(panes):
                box = self.fit(image, QRectF(i % columns * w + 3, i // columns * h + 3, w - 6, h - 6))
                p.drawImage(box, image)
                self.tag(p, box.left() + 8, box.top() + 8, name)
            return
        box = self.fit(self.before, QRectF(self.rect()))
        p.drawImage(box, self.after)
        x = box.left() + box.width() * self.split
        p.save()
        p.setClipRect(QRectF(box.left(), box.top(), x - box.left(), box.height()))
        p.drawImage(box, self.before)
        p.restore()
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(int(x), int(box.top()), int(x), int(box.bottom()))
        self.tag(p, box.left() + 8, box.top() + 8, "Original")
        self.tag(p, box.right() - 62, box.top() + 8, "Result")

    def tag(self, p, x, y, text):
        p.setFont(QFont(self.font().family(), 9))
        r = QRectF(x, y, p.fontMetrics().horizontalAdvance(text) + 14, 21)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, text)

    def mousePressEvent(self, e):
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.before and not (self.side_by_side or self.target):
            box = self.fit(self.before, QRectF(self.rect()))
            self.split = min(1, max(0, (e.position().x() - box.left()) / box.width()))
            self.update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.dropped.emit(e.mimeData().urls()[0].toLocalFile())


class Job(QRunnable):
    """Run a function off the window thread. The function receives a progress(done, total) callback."""

    class Signals(QObject):
        progress = Signal(int, int)
        done = Signal(object)
        failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.setAutoDelete(False)
        self.fn, self.signals = fn, Job.Signals()

    def run(self):
        try:
            result = self.fn(self.signals.progress.emit)
        except Exception as e:
            if not isinstance(e, (ValueError, RuntimeError, OSError)):
                traceback.print_exc()
            self.signals.failed.emit(str(e) or type(e).__name__)
        else:
            self.signals.done.emit(result)


class Player(QThread):
    """Reads video frames ahead of time so playback stays smooth."""

    def __init__(self, video, at):
        super().__init__()
        self.video, self.at, self.stopping = video, at, False
        self.frames = queue.Queue(maxsize=8)

    def run(self):
        frames = self.video.play(self.at)
        try:
            for frame in frames:
                if not self.put(frame):
                    return
            self.put(None)
        except Exception:
            self.put(None)
        finally:
            frames.close()

    def put(self, item):
        while not self.stopping:
            try:
                self.frames.put(item, timeout=0.1)
                return True
            except queue.Full:
                continue
        return False

    def stop(self):
        self.stopping = True
        self.wait()


class Window(QMainWindow):
    SLIDERS = [("strength", "Strength", 0, 100), ("exposure", "Exposure", -100, 100), ("contrast", "Contrast", -100, 100),
               ("highlights", "Highlights", -100, 100), ("shadows", "Shadows", -100, 100),
               ("temperature", "Warmth", -100, 100), ("tint", "Tint", -100, 100), ("saturation", "Saturation", -100, 100)]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PresetLUT {__version__}")
        self.resize(1240, 780)
        self.look, self.look_path, self.baked = Lut.identity(), None, Lut.identity()
        self.picture, self.media, self.video, self.player, self.job = None, None, None, None, None
        self.cancelled = False
        self.view = Preview()
        self.view.dropped.connect(self.open_any)
        self.timer = QTimer(self, timerType=Qt.PreciseTimer, timeout=self.next_frame)
        self.build()
        self.open_media(SAMPLES / "sample_photo.png")

    # ---- layout
    def button(self, text, slot, tip="", main=False):
        b = QPushButton(text, clicked=lambda: slot(), toolTip=tip)
        if main:
            b.setObjectName("main")
        return b

    def build(self):
        side = QVBoxLayout()
        side.setSpacing(7)

        def head(text):
            label = QLabel(text)
            label.setObjectName("head")
            side.addWidget(label)

        head("1  Choose a look")
        self.look_button = self.button("Open look…", self.pick_look,
                                       "Preset .xmp, Lightroom .dng, .cube, .3dl or HALD .png")
        self.match_button = self.button("Match colours of a picture…", self.pick_match,
                                        "Give your photo or video the colours of another picture")
        side.addWidget(self.look_button)
        side.addWidget(self.match_button)
        self.look_label = QLabel("No look yet")
        self.look_label.setObjectName("dim")
        self.look_label.setWordWrap(True)
        side.addWidget(self.look_label)
        self.tune_button = self.button("Tune preset to this picture", self.tune,
                                       "Measure the preset on the picture you are viewing for a closer match")
        self.tune_button.hide()
        side.addWidget(self.tune_button)

        head("2  Preview on")
        side.addWidget(self.button("Open photo or video…", self.pick_media))
        row = QHBoxLayout()
        row.addWidget(self.button("Sample photo", lambda: self.open_media(SAMPLES / "sample_photo.png")))
        row.addWidget(self.button("Sample video", lambda: self.open_media(SAMPLES / "sample_video.mp4")))
        side.addLayout(row)

        head("3  Adjust")
        grid, self.sliders = QGridLayout(), {}
        for r, (key, name, lo, hi) in enumerate(self.SLIDERS):
            s, value = QSlider(Qt.Horizontal), QLabel()
            s.setRange(lo, hi)
            value.setFixedWidth(34)
            value.setAlignment(Qt.AlignRight)
            s.valueChanged.connect(value.setNum)
            s.setValue(getattr(Adjust(), key))
            value.setNum(s.value())
            s.valueChanged.connect(self.rebake)
            self.sliders[key] = s
            for c, w in enumerate((QLabel(name), s, value)):
                grid.addWidget(w, r, c)
        side.addLayout(grid)
        side.addWidget(self.button("Reset sliders", self.reset))

        head("4  Convert")
        self.format = QComboBox()
        self.format.addItems(WRITERS)
        self.format.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.format.setMinimumContentsLength(20)
        side.addWidget(self.format)
        self.convert_button = self.button("Convert to LUT…", self.save_lut, main=True)
        self.export_button = self.button("Save graded photo…", self.save_media)
        self.folder_button = self.button("Convert a whole folder…", self.convert_folder,
                                         "Every look file directly inside one folder, without the sliders")
        for b in (self.convert_button, self.export_button, self.folder_button):
            side.addWidget(b)
        side.addStretch()

        panel = QWidget()
        panel.setLayout(side)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        scroll.setFixedWidth(330)

        bar = QHBoxLayout()
        self.play_button = self.button("Play", self.toggle_play)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 1000)
        self.seek.sliderReleased.connect(self.seek_to)
        self.side_button = QPushButton("Side by side", checkable=True, toggled=self.set_side)
        bar.addWidget(self.play_button)
        bar.addWidget(self.seek, 1)
        bar.addStretch(0)
        bar.addWidget(self.side_button)

        foot = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("dim")
        self.progress = QProgressBar(maximumWidth=220, textVisible=False)
        self.cancel_button = self.button("Cancel", self.cancel)
        foot.addWidget(self.status, 1)
        foot.addWidget(self.progress)
        foot.addWidget(self.cancel_button)
        self.progress.hide()
        self.cancel_button.hide()

        right = QVBoxLayout()
        right.addWidget(self.view, 1)
        right.addLayout(bar)
        right.addLayout(foot)
        main, frame = QHBoxLayout(), QFrame()
        main.addWidget(scroll)
        main.addLayout(right, 1)
        frame.setLayout(main)
        self.setCentralWidget(frame)

    # ---- background work
    def start(self, text, fn, done, can_cancel=False):
        if self.job:
            return
        self.stop_video()
        self.cancelled = False
        job = self.job = Job(fn)

        def finish(message=""):
            self.job = None
            self.progress.hide()
            self.cancel_button.hide()
            self.set_busy(False)
            self.status.setText(message)

        def success(result):
            finish()
            done(result)

        def failure(message):
            finish("Cancelled" if message == "cancelled" else "Did not work: " + message)
            if message != "cancelled":
                QMessageBox.warning(self, "PresetLUT", message)

        job.signals.progress.connect(lambda n, total: (self.progress.setRange(0, total), self.progress.setValue(n)))
        job.signals.done.connect(success)
        job.signals.failed.connect(failure)
        self.set_busy(True)
        self.status.setText(text)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.cancel_button.setVisible(can_cancel)
        QThreadPool.globalInstance().start(job)

    def set_busy(self, busy):
        for b in (self.look_button, self.match_button, self.tune_button, self.convert_button, self.export_button,
                  self.folder_button, self.play_button):
            b.setEnabled(not busy)

    def cancel(self):
        self.cancelled = True

    # ---- looks
    def open_any(self, path):
        if self.job:
            return
        ext = Path(path).suffix.lower()
        if ext == ".png":
            try:
                with Image.open(path) as image:
                    is_look = bool(hald_level(image))
            except OSError:
                is_look = False
        else:
            is_look = ext in LOOKS
        self.open_look(path) if is_look else self.open_media(path)

    def pick_look(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open look", "", filters("Looks", LOOKS))
        if path:
            self.open_look(path)

    def open_look(self, path, extra=None):
        path = Path(path)
        slow = path.suffix.lower() in (".xmp", ".dng")

        def work(progress):
            refs = camera_raw.References(reference_photos(), extra) if slow else None
            return open_look(path, refs, progress)

        def done(look):
            self.view.target = None
            self.look_path = path
            notes = look.notes + (["Tuned to this picture"] if extra else [])
            self.use(look.lut, path.name, notes)
            self.tune_button.setVisible(look.needs_photoshop)

        self.start(f"Reading {path.name}" + (" with Photoshop…" if slow else "…"), work, done)

    def tune(self):
        if self.look_path and self.picture:
            self.open_look(self.look_path, self.picture.copy())

    def pick_match(self):
        path, _ = QFileDialog.getOpenFileName(self, "Picture with the colours you want", "", filters("Photos", PHOTOS))
        if path:
            self.match(path)

    def match(self, path):
        left = self.picture.copy()

        def work(_):
            right = open_photo(path)
            return (*lut_from_pictures(left, right, title=f"Match {Path(path).stem}"), right)

        def done(result):
            lut, same, right = result
            right.thumbnail((1280, 1280))
            self.view.target = to_qimage(right)
            self.tune_button.hide()
            self.look_path = None
            self.use(lut, f"Matched to {Path(path).name}",
                     ["Same shot: the edit's colour change was copied" if same
                      else "Different picture: brightness, contrast and colour mood matched"])

        self.start("Matching colours…", work, done)

    def use(self, lut, name, notes=()):
        self.look = lut
        self.look_label.setText("\n".join([name, *notes]))
        self.rebake()

    # ---- sliders and preview
    def rebake(self, *_):
        if len(self.sliders) < len(self.SLIDERS):
            return
        adjust = Adjust(**{k: s.value() for k, s in self.sliders.items()})
        self.baked = adjust.bake(self.look, max(33, min(self.look.size, 65)) if adjust.neutral else 33)
        self.refresh()

    def reset(self):
        for key, s in self.sliders.items():
            s.blockSignals(True)
            s.setValue(getattr(Adjust(), key))
            s.blockSignals(False)
            s.valueChanged.emit(s.value())

    def refresh(self):
        if self.picture:
            self.view.before = to_qimage(self.picture)
            self.view.after = to_qimage(self.baked.apply_image(self.picture))
            self.view.update()

    def set_side(self, on):
        self.view.side_by_side = on
        self.view.update()

    # ---- photo and video
    def pick_media(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open photo or video", "",
                                              filters("Photos and videos", PHOTOS | VIDEOS))
        if path:
            self.open_media(path)

    def open_media(self, path):
        path = Path(path)
        self.stop_video()
        try:
            if path.suffix.lower() in VIDEOS:
                video = Video.open(path)
                picture, warning = video.frame(0), video.warning
            elif path.suffix.lower() in PHOTOS:
                video, picture, warning = None, open_photo(path), ""
                picture.thumbnail((1280, 1280), Image.LANCZOS)
            else:
                raise ValueError(f"{path.suffix or 'This file type'} is not supported")
        except Exception as e:
            QMessageBox.warning(self, "PresetLUT", f"Could not open {path.name}: {e}")
            return
        self.media, self.video, self.picture = path, video, picture
        for w in (self.play_button, self.seek):
            w.setVisible(bool(video))
        self.seek.setValue(0)
        self.export_button.setText("Save graded video…" if video else "Save graded photo…")
        self.status.setText(warning or path.name)
        self.refresh()

    def position(self):
        return self.seek.value() / 1000 * max(0, self.video.seconds - 0.1)

    def seek_to(self):
        playing = self.player is not None
        self.stop_video()
        try:
            self.picture = self.video.frame(self.position())
        except ValueError:
            return
        self.refresh()
        if playing:
            self.toggle_play()

    def toggle_play(self):
        if self.player:
            self.stop_video()
            return
        if self.seek.value() >= 995:
            self.seek.setValue(0)
        self.clock = self.position()
        self.player = Player(self.video, self.clock)
        self.player.start()
        self.play_button.setText("Pause")
        self.timer.start(round(1000 / min(60, self.video.fps)))

    def next_frame(self):
        try:
            frame = self.player.frames.get_nowait()
        except queue.Empty:
            return
        if frame is None:
            self.stop_video()
            self.seek.setValue(1000)
            return
        self.picture = frame
        self.clock += 1 / self.video.fps
        if not self.seek.isSliderDown() and self.video.seconds:
            self.seek.setValue(min(1000, round(self.clock / self.video.seconds * 1000)))
        self.refresh()

    def stop_video(self):
        self.timer.stop()
        if self.player:
            self.player.stop()
            self.player = None
        self.play_button.setText("Play")

    # ---- saving
    def save_lut(self):
        ext, kind, size = WRITERS[self.format.currentText()]
        path, _ = QFileDialog.getSaveFileName(self, "Save LUT", safe_name(self.look.title) + ext, f"LUT (*{ext})")
        if path:
            self.write(Path(path).with_suffix(ext), kind, size)

    def write(self, path, kind, size):
        adjust = Adjust(**{k: s.value() for k, s in self.sliders.items()})
        try:
            write_lut(adjust.bake(self.look, size), path, kind, size)
        except OSError as e:
            QMessageBox.warning(self, "PresetLUT", f"Could not save: {e}")
            return
        self.status.setText(f"Saved {path}")

    def save_media(self):
        ext = ".mp4" if self.video else (self.media.suffix.lower() if self.media.suffix.lower() != ".bmp" else ".png")
        path, _ = QFileDialog.getSaveFileName(self, "Save", f"{self.media.stem} graded{ext}",
                                              "Video (*.mp4)" if self.video else "Photo (*.png *.jpg *.tif *.webp)")
        if path:
            self.export_media(Path(path))

    def export_media(self, path):
        lut, media, video = self.baked, self.media, self.video

        def work(progress):
            if video:
                video.export(lut, path, lambda share: progress(round(share * 1000), 1000), lambda: self.cancelled)
            elif path.resolve() == media.resolve():
                raise ValueError("choose a different name; the original photo is never overwritten")
            else:
                export_photo(media, lut, path)

        self.start("Saving…", work, lambda _: self.status.setText(f"Saved {path}"), can_cancel=bool(video))

    def convert_folder(self):
        source = QFileDialog.getExistingDirectory(self, "Folder with looks")
        if not source:
            return
        files = sorted(f for f in Path(source).iterdir() if f.suffix.lower() in LOOKS)
        if not files:
            QMessageBox.information(self, "PresetLUT", "There are no look files directly inside this folder.")
            return
        target = QFileDialog.getExistingDirectory(self, "Save the LUTs in")
        if not target:
            return
        names = "\n".join(f.name for f in files[:12]) + ("\n…" if len(files) > 12 else "")
        ask = QMessageBox.question(self, "PresetLUT", f"Convert these {len(files)} files?\n\n{names}")
        if ask == QMessageBox.Yes:
            self.run_folder(files, Path(target))

    def run_folder(self, files, target):
        ext, kind, size = WRITERS[self.format.currentText()]

        def work(progress):
            refs = (camera_raw.References(reference_photos())
                    if any(f.suffix.lower() in (".xmp", ".dng") for f in files) else None)
            bad = []
            for i, f in enumerate(files):
                if self.cancelled:
                    raise RuntimeError("cancelled")
                progress(i, len(files))
                try:
                    out = target / (safe_name(f.stem) + ext)
                    if out.exists():
                        raise ValueError("already exists in the output folder")
                    write_lut(open_look(f, refs).lut, out, kind, size)
                except Exception as e:
                    bad.append(f"{f.name}: {e}")
            return bad

        def done(bad):
            self.status.setText(f"Converted {len(files) - len(bad)} of {len(files)} into {target}")
            if bad:
                QMessageBox.warning(self, "PresetLUT", "Skipped:\n" + "\n".join(bad[:15]))

        self.start(f"Converting {len(files)} files…", work, done, can_cancel=True)

    def closeEvent(self, event):
        self.cancelled = True
        self.stop_video()
        QThreadPool.globalInstance().waitForDone(5000)
        event.accept()


def run():
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window()
    window.show()
    return app.exec()
