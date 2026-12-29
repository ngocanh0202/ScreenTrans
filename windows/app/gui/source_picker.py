"""Choose a Windows capture target and draw a region on that target's own pixels."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from time import monotonic

from PySide6.QtCore import QObject, QPoint, QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QRubberBand, QSizePolicy, QVBoxLayout, QWidget)

from app.gui.icons import outline_icon
from app.gui.overlay import screen_for_physical
from app.gui.selector import MIN_SIZE
from app.gui.theme import COLORS
from app.gui.win32 import exclude_from_capture
from app.screen_session import CaptureSource, NormalizedRegion


class CaptureTasks(QObject):
    _finished = Signal(object, object, object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="screen-capture")
        self._closed = False
        self._finished.connect(self._deliver, Qt.QueuedConnection)

    def submit(self, work, done) -> None:
        if self._closed:
            return
        future = self._pool.submit(work)

        def finished(future):
            if not future.cancelled() and not self._closed:
                error = future.exception()
                self._finished.emit(done, None if error else future.result(), error)

        future.add_done_callback(finished)

    @Slot(object, object, object)
    def _deliver(self, done, result, error) -> None:
        if not self._closed:
            done(result, error)

    def shutdown(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)


class SourcePicker(QDialog):
    refresh_requested = Signal()
    preview_requested = Signal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        _style_dialog(self)
        self.setWindowTitle("Chọn nguồn chụp")
        self.resize(780, 450)
        self.setMinimumSize(590, 360)
        self.status = QLabel("Đang tìm cửa sổ và màn hình…")
        self.status.setWordWrap(True)
        self.sources = QListWidget()
        self.sources.setAccessibleName("Cửa sổ và màn hình có thể chụp")
        self.sources.setTextElideMode(Qt.ElideMiddle)
        self.sources.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.source_filter = QComboBox()
        self.source_filter.setAccessibleName("Loại nguồn chụp")
        for label, kind in (("Tất cả nguồn", ""), ("Màn hình", "monitor"), ("Cửa sổ", "window")):
            self.source_filter.addItem(label, kind)
        self.source_filter.currentIndexChanged.connect(self._filter_sources)
        self.preview_title = QLabel("Ảnh xem trước")
        self.preview_title.setTextFormat(Qt.PlainText)
        self.preview_title.setWordWrap(True)
        self.preview_image = QLabel("Chọn một nguồn để xem trước.")
        self.preview_image.setAccessibleName("Ảnh xem trước nguồn chụp")
        self.preview_image.setObjectName("sourcePreview")
        self.preview_image.setMinimumSize(260, 200)
        self.preview_image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.preview_image.setAlignment(Qt.AlignCenter)
        self.preview_image.setWordWrap(True)
        self._preview_timer = QTimer(self, singleShot=True, interval=150)
        self._preview_timer.timeout.connect(self._request_preview)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.confirm = self.buttons.button(QDialogButtonBox.Ok)
        self.confirm.setText("Chọn nguồn")
        self.confirm.setIcon(outline_icon("check"))
        self.confirm.setEnabled(False)
        self.buttons.button(QDialogButtonBox.Cancel).setText("Hủy")
        self.buttons.button(QDialogButtonBox.Cancel).setIcon(outline_icon("close"))
        refresh = QPushButton("Làm mới danh sách")
        refresh.setIcon(outline_icon("refresh"))
        refresh.clicked.connect(self.refresh_requested)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.sources.currentItemChanged.connect(self._selection_changed)
        self.sources.itemActivated.connect(lambda _: self.accept())
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.source_filter)  # the box has its own row; "Làm mới" sits with the dialog's buttons
        self.buttons.addButton(refresh, QDialogButtonBox.ResetRole)
        columns = QHBoxLayout()
        columns.addWidget(self.sources, 1)
        preview = QVBoxLayout()
        preview.addWidget(self.preview_title)
        preview.addWidget(self.preview_image, 1)
        columns.addLayout(preview, 1)
        layout.addLayout(columns, 1)
        layout.addWidget(self.buttons)

    def set_sources(self, sources: list[CaptureSource], error: Exception | None = None) -> None:
        self.sources.clear()
        self.status.setText(str(error) if error else (
            "Chọn một màn hình hoặc cửa sổ." if sources else "Chưa tìm được nguồn chụp. Hãy làm mới danh sách."))
        for source in sources:
            item = QListWidgetItem(source.label if source.kind == "monitor" else f"Cửa sổ · {source.label}")
            item.setData(Qt.UserRole, source)
            item.setToolTip(source.label)
            self.sources.addItem(item)
        self._filter_sources()

    def _filter_sources(self) -> None:
        kind = self.source_filter.currentData()
        for row in range(self.sources.count()):
            item = self.sources.item(row)
            item.setHidden(bool(kind and item.data(Qt.UserRole).kind != kind))
        current = self.sources.currentItem()
        if current is not None and current.isHidden():
            self.sources.setCurrentRow(-1)

    def _selection_changed(self, current, _previous) -> None:
        self.confirm.setEnabled(current is not None)
        self._preview_timer.stop()
        source = self.selection()
        self.preview_title.setText(source.label if source else "Ảnh xem trước")
        self.preview_image.setText("Đang lấy ảnh xem trước…" if source else "Chọn một nguồn để xem trước.")
        if source:
            self._preview_timer.start()

    def _request_preview(self) -> None:
        if source := self.selection():
            self.preview_requested.emit(source)

    def show_preview(self, source, image) -> None:
        if source != self.selection():
            return
        if image is None:
            self.preview_image.setText("Ảnh xem trước tạm thời không có.")
            return
        self.preview_image.setPixmap(_pixmap(image).scaled(self.preview_image.size(), Qt.KeepAspectRatio,
                                                           Qt.SmoothTransformation))

    def selection(self) -> CaptureSource | None:
        item = self.sources.currentItem()
        return item.data(Qt.UserRole) if item else None


class RegionSurface(QWidget):
    selected = Signal(object)

    def __init__(self, image, parent=None) -> None:
        super().__init__(parent)
        self._pixmap = _pixmap(image)
        self._origin = None
        self._selection = None
        self._rubber = QRubberBand(QRubberBand.Rectangle, self)

    def _image_rect(self) -> QRect:
        size = self._pixmap.size()
        size.scale(self.size(), Qt.KeepAspectRatio)
        return QRect(QPoint((self.width() - size.width()) // 2, (self.height() - size.height()) // 2), size)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.black)
        painter.drawPixmap(self._image_rect(), self._pixmap)

    def mousePressEvent(self, event) -> None:
        point = event.position().toPoint()
        if event.button() == Qt.LeftButton and self._image_rect().contains(point):
            self._origin = point
            self._selection = None
            self._rubber.setGeometry(QRect(point, point))
            self._rubber.show()
            self.selected.emit(None)

    def _move_selection(self, point: QPoint) -> QRect:
        chosen = QRect(self._origin, point).normalized().intersected(self._image_rect())
        self._rubber.setGeometry(chosen)
        return chosen

    def mouseMoveEvent(self, event) -> None:
        if self._origin is not None:
            self._move_selection(event.position().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._origin is None:
            return
        chosen = self._move_selection(event.position().toPoint())
        self._origin = None
        area = self._image_rect()
        region = NormalizedRegion((chosen.left() - area.left()) / area.width(),
                                  (chosen.top() - area.top()) / area.height(),
                                  (chosen.right() + 1 - area.left()) / area.width(),
                                  (chosen.bottom() + 1 - area.top()) / area.height())
        if min(region.pixels(self._pixmap.width(), self._pixmap.height())[2:]) >= MIN_SIZE:
            self._selection = region
            self.selected.emit(region)
        else:
            self._rubber.hide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._selection is not None:
            area = self._image_rect()
            left, top, width, height = self._selection.pixels(area.width(), area.height())
            self._rubber.setGeometry(QRect(area.left() + left, area.top() + top, width, height))


class RegionPicker(QDialog):
    def __init__(self, frame, parent=None) -> None:
        super().__init__(parent)
        _style_dialog(self)
        self.setWindowTitle("Xác nhận vùng dịch")
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.region = None
        self.surface = RegionSurface(frame.image)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.confirm = buttons.button(QDialogButtonBox.Ok)
        self.confirm.setText("Dùng vùng này")
        self.confirm.setEnabled(False)
        buttons.button(QDialogButtonBox.Cancel).setText("Hủy")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.surface.selected.connect(self._selected)
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        hint = QLabel("Kéo để chọn vùng dịch · Enter xác nhận · Esc hủy")
        hint.setWordWrap(True)
        header.addWidget(hint, 1)
        header.addWidget(buttons)
        layout.addLayout(header)
        layout.addWidget(self.surface, 1)
        self._bounds = frame.bounds

    def open_fullscreen(self) -> None:
        left, top, width, height = self._bounds
        screen = screen_for_physical(left + width / 2, top + height / 2)
        self.winId()
        if screen is not None:
            self.windowHandle().setScreen(screen)
            self.setGeometry(screen.geometry())
        self.setWindowState(self.windowState() | Qt.WindowFullScreen)
        self.open()

    def _selected(self, region) -> None:
        self.region = region
        self.confirm.setEnabled(region is not None)
        if region is not None:
            self.confirm.setFocus()


def _pixmap(image) -> QPixmap:
    image = image.convert("RGB")
    return QPixmap.fromImage(QImage(image.tobytes(), image.width, image.height, image.width * 3, QImage.Format_RGB888))


def _style_dialog(dialog: QDialog) -> None:
    dialog.setStyleSheet(f"""
        QDialog {{ background: {COLORS['bg_page']}; color: {COLORS['text_primary']}; }}
        QLabel, QListWidget, QPushButton, QComboBox {{ color: {COLORS['text_primary']}; }}
        QListWidget, QPushButton {{ background: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; }}
        QComboBox, QComboBox QAbstractItemView {{
            background: {COLORS['bg_surface_elevated']}; color: {COLORS['text_primary']};
            border: 1px solid {COLORS['border']}; selection-background-color: {COLORS['primary']};
            selection-color: {COLORS['text_on_primary']};
        }}
        QPushButton, QComboBox {{ border-radius: 6px; padding: 8px; }}
        QPushButton:focus, QComboBox:focus {{ border-color: {COLORS['primary']}; }}
        QListWidget::item {{ padding: 8px; }}
        QListWidget::item:selected, QPushButton:hover {{ background: {COLORS['primary']}; color: {COLORS['text_on_primary']}; }}
        QLabel#sourcePreview {{ background: {COLORS['bg_surface']}; border: 1px solid {COLORS['border']}; }}
        QPushButton:disabled {{ color: {COLORS['text_secondary']}; }}
    """)


READABLE = ("ready", "waiting")
MAX_TILES = 6  # sources offered on the home page


class SelectedCapture(QObject):
    """Keep a committed capture intact while the user previews a replacement."""

    selection_changed = Signal()
    frame_changed = Signal()
    message = Signal(str)

    def __init__(self, backend, parent=None) -> None:
        super().__init__(parent)
        self.backend = backend
        self.tasks = CaptureTasks(self)
        self.source = None
        self.regions = []
        self.ignore = []
        self.scope = "region"
        self.frame = None
        self.last_frame = None     # the same, but kept when the source is gone, until another one is chosen
        self.status = "waiting"
        self.revision = 0
        self.dialog = None
        self._loading = False
        self._reading = 0          # capture reads in flight (poll and read_once share it)
        self._once_request = 0
        self._tiles = None         # (kind, known, done) of the sources the home page wants to offer
        self._tiles_run = 0        # raised by whatever ends a running list of them
        self._listing = False
        self.can_read = lambda source: True
        self._fresh_after = 0.0
        self._poll = QTimer(self)
        self._poll.setInterval(350)
        self._poll.timeout.connect(self._poll_frame)

    def require(self, scope, parent, done) -> None:
        if self.source is None or self.status == "expired":
            self.choose_source(parent, lambda: self.require(scope, parent, done))
        elif scope == "region" and not self.regions:
            self.choose_region(parent, done=done)
        else:
            self._set_scope(scope)
            done()

    def choose_source(self, parent, done=None) -> None:
        if self._loading or self.dialog:
            return
        self._tiles_run += 1  # the picker lists the sources itself, and with that the older tokens are gone
        picker = SourcePicker(parent)
        self.dialog = picker
        latest_preview = None
        preview_busy = False

        def populate(sources, error):
            if self.dialog is picker:
                picker.set_sources(sources or [], error)

        def refresh():
            self.tasks.submit(self.backend.list_sources, populate)

        def preview(candidate):
            nonlocal latest_preview, preview_busy
            latest_preview = candidate
            if preview_busy:
                return
            fetch = getattr(self.backend, "preview", None)
            if fetch is None:
                picker.show_preview(candidate, None)
                return
            preview_busy = True

            def ready(image, error):
                nonlocal preview_busy
                preview_busy = False
                if self.dialog is picker:
                    picker.show_preview(candidate, image)
                    if latest_preview != candidate and latest_preview == picker.selection():
                        preview(latest_preview)

            self.tasks.submit(lambda: fetch(candidate.source_id), ready)

        def finished(result):
            self.dialog = None
            candidate = picker.selection() if result == QDialog.Accepted else None
            picker.deleteLater()
            if candidate is not None:
                self.use(candidate, done)
            else:
                self._list_tiles()

        picker.refresh_requested.connect(refresh)
        picker.preview_requested.connect(preview)
        picker.finished.connect(finished)
        picker.capture_excluded = exclude_from_capture(int(picker.winId()))
        picker.open()
        refresh()

    def use(self, candidate, done=None) -> None:
        """Open this source and take it at once: the scope stays, a region is chosen later."""
        if self._loading or self.dialog:
            return
        self._loading = True
        self._tiles_run += 1

        def load():
            source = replace(candidate, source_id=self._open(candidate))
            try:
                status, frame = self.backend.read(source.source_id, wait=1.6)
                if frame is None:
                    raise RuntimeError("Không thể lấy ảnh từ nguồn đã chọn. Hãy mở nguồn rồi thử lại.")
                return source, status, frame
            except Exception:
                self.backend.close(source.source_id)
                raise

        def loaded(result, error):
            self._loading = False
            if error:
                self.message.emit(str(error))
                self._list_tiles()
                return
            self._tiles = None
            source, status, frame = result
            self._commit(source, status, frame, self.scope, done)

        self.tasks.submit(load, loaded)

    def _open(self, candidate) -> str:
        """The backend forgets a list after two minutes, or once there is a newer one: look for the source again."""
        try:
            return self.backend.open(candidate.source_id)
        except Exception:
            alike = [s for s in self.backend.list_sources()
                     if (s.kind, s.label, s.app_id) == (candidate.kind, candidate.label, candidate.app_id)]
            if not alike:
                gone = "Cửa sổ đó đã đóng" if candidate.kind == "window" else "Màn hình đó không còn nữa"
                raise RuntimeError(f"{gone}. Hãy chọn nguồn khác.") from None
            same = next((s for s in alike if s.bounds == candidate.bounds), None)
            if same is None and len(alike) > 1:  # it was moved, and another one looks like it
                raise
            return self.backend.open((same or alike[0]).source_id)

    # ---- the sources offered on the home page ----------------------------------------------------------------------
    def list_tiles(self, kind, known, done) -> None:
        """Give `done` up to MAX_TILES sources of this kind, those of the apps in `known` first, as (source, picture)
        pairs: at once without pictures, then again with each picture that arrives. A newer call replaces this one, and
        waits until what runs now is over. While a source is chosen nothing is listed; if none was, it starts again."""
        self._tiles = kind, known, done
        self._tiles_run += 1
        self._list_tiles()

    def stop_tiles(self) -> None:
        """Nobody looks at them any more."""
        self._tiles = None
        self._tiles_run += 1

    def _list_tiles(self) -> None:
        if self._tiles is None or self._listing or self._loading or self.dialog:
            return
        kind, known, done = self._tiles
        run, tiles = self._tiles_run, []
        fetch = getattr(self.backend, "preview", None)
        self._listing = True

        def listed(sources, error):
            if run == self._tiles_run:
                if error:
                    self.message.emit(str(error))
                offered = sorted((s for s in sources or [] if s.kind == kind), key=lambda s: s.app_id not in known)
                tiles.extend((source, None) for source in offered[:MAX_TILES])
                done(list(tiles))
            next_picture(0)

        def next_picture(index):
            """One at a time, so that a click on a tile waits for no more than one of them."""
            if run != self._tiles_run:
                self._listing = False
                self._list_tiles()
            elif index == len(tiles) or fetch is None:
                self._listing = False
            else:
                source = tiles[index][0]
                self.tasks.submit(lambda: fetch(source.source_id), lambda image, _: arrived(index, image))

        def arrived(index, image):
            if run == self._tiles_run and image is not None:
                tiles[index] = tiles[index][0], image
                done(list(tiles))
            next_picture(index + 1)

        self.tasks.submit(self.backend.list_sources, listed)

    def _commit(self, source, status, frame, scope, done) -> None:
        previous = self.source
        self.source, self.status, self.frame, self.scope = source, status, frame, scope
        self.last_frame = frame
        self.regions = []
        self.ignore = []
        self._fresh_after = 0.0
        self._changed()
        self._poll.start()
        if previous is not None:
            self._close(previous)
        if done:
            done()

    def choose_region(self, parent, purpose="replace", done=None) -> None:
        if self._loading or self.dialog:
            return
        if self.source is None or self.status == "expired":
            self.choose_source(parent, lambda: self.choose_region(parent, done=done))
            return
        selected = self.source
        self._loading = True

        def loaded(result, error):
            self._loading = False
            if self.source != selected:
                return
            frame = result[1] if result else None
            if frame is None:
                self.message.emit(str(error) if error else "Nguồn đang tạm dừng. Hãy mở lại nguồn trước khi chọn vùng.")
                return

            def confirmed(region):
                if region is None:
                    return
                if purpose == "ignore":
                    self.ignore.append(region)
                elif purpose == "add":
                    self.regions.append(region)
                else:
                    self.regions = [region]
                if purpose != "ignore":
                    self.scope = "region"
                self._changed()
                if done:
                    done()

            self._pick_region(frame, parent, confirmed)

        self.tasks.submit(lambda: self.backend.read(selected.source_id, wait=1.4), loaded)

    def _pick_region(self, frame, parent, done) -> None:
        picker = RegionPicker(frame, parent)
        self.dialog = picker

        def finished(result):
            self.dialog = None
            region = picker.region if result == QDialog.Accepted else None
            picker.deleteLater()
            done(region)

        picker.finished.connect(finished)
        picker.open_fullscreen()
        picker.capture_excluded = exclude_from_capture(int(picker.winId()))

    def set_scope(self, scope, parent) -> None:
        if self.source is not None and scope == "region" and not self.regions:
            self.choose_region(parent)
        else:
            self._set_scope(scope)

    def _set_scope(self, scope) -> None:
        if scope != self.scope:
            self.scope = scope
            self._changed()

    def clear_regions(self) -> None:
        self.regions = []
        self.ignore = []
        self._changed()

    def _changed(self) -> None:
        self.revision += 1
        self.selection_changed.emit()

    def _close(self, source) -> None:
        self.tasks.submit(lambda: self.backend.close(source.source_id), lambda *_: None)

    def read_once(self, done) -> None:
        source, revision = self.source, self.revision
        if source is None:
            return
        self._once_request += 1
        request = self._once_request
        if not self.can_read(source):
            done(None, RuntimeError("Windows không loại được giao diện ScreenTrans khỏi ảnh. Hãy đóng bằng X hoặc chọn một cửa sổ làm nguồn."))
            return
        self._reading += 1

        def loaded(result, error):
            self._reading -= 1
            if request == self._once_request and self.source == source and self.revision == revision:
                if result:
                    self._receive(*result)
                done(result[1] if result else None, error)

        after = self._fresh_after
        snapshot = getattr(self.backend, "snapshot", None)
        work = (lambda: snapshot(source.source_id)) if snapshot else lambda: self._read(source.source_id, 1.3, after)
        self.tasks.submit(work, loaded)

    def require_fresh_frame(self) -> None:
        self._fresh_after = monotonic()

    def _read(self, source_id, wait, after):
        if after:
            return self.backend.read(source_id, wait=wait, after=after)
        return self.backend.read(source_id, wait=wait)

    def _poll_frame(self) -> None:
        if self._reading or self._loading or self.source is None:
            return
        source = self.source
        if not self.can_read(source):
            # Keep ticking (cheap, reads nothing) so Live resumes on its own once unblocked.
            if not self._fresh_after:
                self.require_fresh_frame()
            self._receive("blocked", None)
            return
        self._reading += 1

        def loaded(result, error):
            self._reading -= 1
            if self.source == source:
                self._receive(*result) if result else self._receive("paused", None)

        after = self._fresh_after
        snapshot = getattr(self.backend, "snapshot", None)
        if after and snapshot:
            # A still screen never sends a frame newer than the block: take one now.
            work = lambda: snapshot(source.source_id)
        else:
            work = lambda: self._read(source.source_id, 0.0, after)
        self.tasks.submit(work, loaded)

    def _receive(self, status, frame) -> None:
        """Keep the last good frame through transient states; only a new geometry, a first frame, a switch
        between readable and unreadable states or another unreadable state (its message differs) is worth
        telling listeners about. Live restarts only when its frame key changes, never on a status alone."""
        previous, previous_status = self.frame, self.status
        if frame is not None or status == "expired":
            self.frame = frame
            self.last_frame = frame or self.last_frame
        self.status = status
        changed = ((status in READABLE) != (previous_status in READABLE)
                   or (status not in READABLE and status != previous_status)
                   or (previous is None) != (self.frame is None)
                   or (frame is not None and frame.geometry_revision != previous.geometry_revision))
        if frame is not None:
            self._fresh_after = 0.0
        if status == "expired":
            self._poll.stop()
        if changed:
            self.frame_changed.emit()

    def shutdown(self) -> None:
        self._poll.stop()
        self.stop_tiles()
        if self.dialog:
            self.dialog.reject()
        self.tasks.shutdown()
