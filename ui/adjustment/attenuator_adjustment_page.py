"""Native group-aware Attenuator Adjustment operation."""

import threading
import time

from PyQt6.QtCore import QObject, QThread, QTimer, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.maintenance.emission_counter import count_burn
from core.adjustment.service import (
    ADJUSTMENT_GUIDE,
    AdjustmentHistory,
    AttenuatorAdjustmentRunner,
    PHASE_SET_ATT,
    classify_intensity,
    plan_phases,
    save_group_att,
    validate_att_value,
    validate_adjustment_channel,
)
from core.hardware.factory import create_spectrometer_controller
from core.hardware.high_voltage import run_blocked_reason
from core.hardware.page1_timing import page1_ms
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup, MasterElement
from ui.adjustment.adjustment_graph import AdjustmentGraphWidget
from import_data.constants import (
    ATT_ADJUSTMENT_MAX_READINGS,
    ATT_ADJUSTMENT_TARGET_MAX,
    ATT_ADJUSTMENT_TARGET_MIN,
)
from ui.theme import COLORS
from ui.anainf.page_02_attenuator import ordered_selected_elements


# Run buttons: Stop is red while it can be used; anything that cannot be used
# right now is greyed out so the operator can see it is not available.
BUTTON_STYLE = (
    "QPushButton{background:#e1e1e1;color:#000000;border:1px solid #8a8a8a;"
    "padding:4px 14px;}"
    "QPushButton:disabled{background:#c9c6be;color:#8f8f8f;border:1px solid #b5b2aa;}"
)
START_STYLE = (
    "QPushButton{background:#2e8b57;color:white;font-weight:bold;"
    "border:1px solid #1f6b40;padding:4px 14px;}"
    "QPushButton:disabled{background:#c9c6be;color:#8f8f8f;border:1px solid #b5b2aa;}"
)
STOP_STYLE = (
    "QPushButton{background:#c0392b;color:white;font-weight:bold;"
    "border:1px solid #8e2a20;padding:4px 14px;}"
    "QPushButton:disabled{background:#c9c6be;color:#8f8f8f;border:1px solid #b5b2aa;}"
)
PROGRESS_STYLE = (
    "QProgressBar{border:1px solid #8a8a8a;background:#ffffff;color:#000000;"
    "text-align:center;height:18px;}"
    "QProgressBar::chunk{background:#7fb8e8;}"
)

STATE_COLORS = {
    "target": COLORS["green"],
    "low": COLORS["amber"],
    "high": COLORS["amber"],
    "overflow": COLORS["red"],
}


def adjustment_guidance_text() -> str:
    """Manual section 6 reference table, as one line of operator guidance."""
    rows = "; ".join(
        f"{unit}: scale {scale}, graduation {graduation}, integration {integ}"
        for unit, scale, graduation, integ in ADJUSTMENT_GUIDE
    )
    return (
        f"Target intensity {ATT_ADJUSTMENT_TARGET_MIN:.1f}-{ATT_ADJUSTMENT_TARGET_MAX:.1f} "
        f"(0.8 or more overflows). Manual reference: {rows}. "
        "Integration time comes from this group's Page 1."
    )


def load_adjustment_context(session, group_id: int) -> dict:
    """Load the group's selected channels and its Page 1 condition."""
    group = session.get(AnalyticalGroup, group_id)
    if group is None:
        raise ValueError(f"Analytical Group {group_id} does not exist")

    channel_data = group.page_03_channel if isinstance(group.page_03_channel, list) else []
    master_elements = session.query(MasterElement).order_by(MasterElement.itg_no).all()
    selected_elements = ordered_selected_elements(channel_data, master_elements)
    channel_by_itg = {}
    for channel in channel_data:
        try:
            channel_by_itg[int(channel.get("itg"))] = channel
        except (AttributeError, TypeError, ValueError):
            continue

    saved_att = {}
    for row in (group.page_02_attenuator or {}).get("rows", []):
        try:
            saved_att[int(row.get("itg_no"))] = int(row.get("att_value", 0))
        except (AttributeError, TypeError, ValueError):
            continue

    channels = []
    for element in selected_elements:
        channel = channel_by_itg.get(int(element.itg_no), {})
        seq = str(channel.get("seq", ""))
        condition = group.page_01_source or {}
        group_integration_ms = page1_ms(condition.get(f"integ_seq{seq}", 0))
        channels.append(
            {
                "itg": int(element.itg_no),
                "ele": element.ele_name or "",
                "wavelength": element.wavelength or "",
                "seq": seq,
                "source": condition.get(f"source_seq{seq}", ""),
                "group_integration_ms": group_integration_ms,
                "att_value": saved_att.get(int(element.itg_no), 0),
            }
        )

    return {
        "group": group,
        "condition": group.page_01_source or {},
        "channels": channels,
    }


class AdjustmentWorker(QObject):
    reading_ready = pyqtSignal(object)
    status_changed = pyqtSignal(str)
    phase_changed = pyqtSignal(str)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, condition, channel, att_value):
        super().__init__()
        self.condition = condition
        self.channel = channel
        self._att_value = att_value
        self._att_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._controller = None

    def update_att(self, att_value: int):
        """Store a new ATT; the loop in run() applies it before the next reading.

        Called straight from the page (GUI thread). run() blocks this thread's
        event loop, so a queued slot would never be delivered.
        """
        value = validate_att_value(att_value)
        with self._att_lock:
            self._att_value = value

    @pyqtSlot()
    def stop(self):
        self._stop_event.set()

    @pyqtSlot()
    def run(self):
        controller = None
        runner = None
        try:
            controller = create_spectrometer_controller()
            self._controller = controller
            if not controller.connect():
                raise RuntimeError("Unable to connect to the spectrometer")
            runner = AttenuatorAdjustmentRunner(controller)
            self.status_changed.emit("Measuring selected channel...")
            while not self._stop_event.is_set():
                with self._att_lock:
                    att_value = self._att_value
                reading = runner.measure_once(
                    self.condition,
                    self.channel,
                    att_value,
                    on_phase=self.phase_changed.emit,
                )
                count_burn()
                self.reading_ready.emit(reading)
                self._stop_event.wait(0.2)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if runner is not None:
                runner.shutdown()
            elif controller is not None:
                try:
                    controller.shutdown()
                except Exception:
                    pass
            if controller is not None:
                try:
                    controller.close()
                except Exception:
                    pass
            self._controller = None
            self.finished.emit()


class AttenuatorAdjustmentPage(QWidget):
    """Operator page for selecting and accepting production ATT."""

    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()
        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name
        self._context = {}
        self._thread = None
        self._worker = None
        self._history = AdjustmentHistory()
        self._last_applied_att = None
        self._measured_channel = None
        self._cycle_start = None
        self._cycle_total_ms = 1
        self._phase_name = ""
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(100)
        self._progress_timer.timeout.connect(self._tick_progress)
        self.setStyleSheet(
            "QWidget{background:#d4d0c8;color:#000000;}"
            "QLabel{color:#000000;}"
            + BUTTON_STYLE
            + "QComboBox:disabled,QSpinBox:disabled{color:#8f8f8f;}"
        )
        self._build_ui()
        self._load()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(6)

        title = QLabel(f"Attenuator Adjustment - {self.group_name}")
        title.setStyleSheet("background:#5c9bd5;color:white;font:bold 10pt Arial;padding:5px;")
        root.addWidget(title)

        # One compact control strip: channel, ATT, and the run buttons.
        strip = QHBoxLayout()
        strip.setSpacing(8)
        strip.addWidget(QLabel("Channel"))
        self.channel_combo = QComboBox()
        self.channel_combo.setMinimumWidth(170)
        self.channel_combo.currentIndexChanged.connect(self._on_channel_changed)
        strip.addWidget(self.channel_combo)
        strip.addSpacing(8)
        strip.addWidget(QLabel("ATT (0-63)"))
        self.att_spin = QSpinBox()
        self.att_spin.setRange(0, 63)
        self.att_spin.setFixedWidth(72)
        self.att_spin.valueChanged.connect(self._on_att_changed)
        strip.addWidget(self.att_spin)
        strip.addSpacing(8)
        self.start_button = QPushButton("Start")
        self.start_button.clicked.connect(self._on_start)
        self.start_button.setStyleSheet(START_STYLE)
        self.start_button.setProperty("keepStyle", True)
        strip.addWidget(self.start_button)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self._on_stop)
        self.stop_button.setStyleSheet(STOP_STYLE)
        self.stop_button.setProperty("keepStyle", True)
        self.stop_button.setEnabled(False)
        strip.addWidget(self.stop_button)
        self.clear_button = QPushButton("Clear")
        self.clear_button.clicked.connect(self._on_clear)
        self.clear_button.setStyleSheet(BUTTON_STYLE)
        self.clear_button.setProperty("keepStyle", True)
        strip.addWidget(self.clear_button)
        self.accept_button = QPushButton("Accept ATT")
        self.accept_button.clicked.connect(self._on_accept)
        self.accept_button.setStyleSheet(BUTTON_STYLE)
        self.accept_button.setProperty("keepStyle", True)
        self.accept_button.setEnabled(False)
        strip.addWidget(self.accept_button)
        strip.addStretch()
        root.addLayout(strip)

        info = QHBoxLayout()
        self._sequence_label = QLabel()
        info.addWidget(self._sequence_label)
        info.addStretch()
        self._status = QLabel("Ready")
        info.addWidget(self._status)
        root.addLayout(info)

        # Shows that a reading is in progress and which step it is on.
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setStyleSheet(PROGRESS_STYLE)
        self._reset_progress()
        root.addWidget(self._progress)

        # Graph on the left, readout and recent readings on the right.
        body = QHBoxLayout()
        body.setSpacing(8)
        self.graph = AdjustmentGraphWidget()
        body.addWidget(self.graph, stretch=1)

        side = QWidget()
        side.setFixedWidth(260)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        side_layout.setSpacing(4)
        side_layout.addWidget(QLabel("Intensity"))
        self._current_intensity = QLabel("\u2014")
        self._current_intensity.setStyleSheet("font:bold 30pt Arial;")
        side_layout.addWidget(self._current_intensity)
        self._state_label = QLabel("")
        self._state_label.setStyleSheet("font:bold 10pt Arial;")
        side_layout.addWidget(self._state_label)
        self._average_intensity = QLabel("Average \u2014")
        side_layout.addWidget(self._average_intensity)
        self._count_label = QLabel(f"Readings 0 / {ATT_ADJUSTMENT_MAX_READINGS}")
        side_layout.addWidget(self._count_label)

        self.readings_table = QTableWidget(0, 4)
        self.readings_table.setHorizontalHeaderLabels(["Time", "ATT", "Intensity", "State"])
        self.readings_table.verticalHeader().setVisible(False)
        self.readings_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.readings_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.readings_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        side_layout.addWidget(self.readings_table, stretch=1)
        body.addWidget(side)
        root.addLayout(body, stretch=1)

        self._guidance_label = QLabel()
        self._guidance_label.setWordWrap(True)
        self._guidance_label.setStyleSheet(f"color:{COLORS['muted']};font:8pt Arial;")
        root.addWidget(self._guidance_label)

    def _load(self):
        session = get_session()
        try:
            self._context = load_adjustment_context(session, self.group_id)
        finally:
            session.close()

        self.graph.set_target_band(ATT_ADJUSTMENT_TARGET_MIN, ATT_ADJUSTMENT_TARGET_MAX)
        self._guidance_label.setText(adjustment_guidance_text())
        for channel in self._context["channels"]:
            self.channel_combo.addItem(
                f"{channel['itg']}: {channel['ele']}", channel
            )
        if not self._context["channels"]:
            self._status.setText("No valid selected analytical channels are configured.")
            self.start_button.setEnabled(False)
            self.accept_button.setEnabled(False)
        else:
            self._on_channel_changed(0)

    def _selected_channel(self):
        channel = self.channel_combo.currentData()
        return channel if isinstance(channel, dict) else None

    def _is_measured(self, channel):
        measured = self._measured_channel
        return measured is not None and measured.get("itg") == channel.get("itg")

    def _on_channel_changed(self, _index):
        channel = self._selected_channel()
        if not channel:
            return
        self.att_spin.setValue(int(channel.get("att_value", 0)))
        if self._worker is None and not self._is_measured(channel):
            # Readings belong to the channel they were measured on.
            self._measured_channel = None
            self._on_clear()
        seconds = channel.get("group_integration_ms", 0) / 1000
        self._sequence_label.setText(
            f"SEQ {channel.get('seq') or '\u2014'}  \u00b7  "
            f"Source {channel.get('source') or '\u2014'}  \u00b7  "
            f"Integration {seconds:g} s (from Page 1)"
        )

    def _on_start(self):
        channel = self._selected_channel()
        if not channel:
            self._show_warning("Select an analytical channel first.")
            return
        valid, message = validate_adjustment_channel(channel)
        if not valid:
            self._show_warning(message)
            return
        if self._thread is not None:
            return
        blocked = run_blocked_reason()
        if blocked:
            self._show_warning(blocked)
            return

        self._history = AdjustmentHistory()
        self._last_applied_att = None
        self._measured_channel = channel
        self._on_clear()
        self.channel_combo.setEnabled(False)
        self.accept_button.setEnabled(False)
        self._worker = AdjustmentWorker(
            self._context["condition"],
            channel,
            self.att_spin.value(),
        )
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.reading_ready.connect(self._on_reading)
        self._worker.status_changed.connect(self._status.setText)
        self._worker.phase_changed.connect(self._on_phase)
        self._worker.failed.connect(self._on_worker_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._cycle_total_ms = max(
            1, sum(ms for _name, ms in plan_phases(self._context["condition"], channel))
        )
        self._cycle_start = None
        self._progress.setFormat("Starting...")
        self._progress_timer.start()
        self._thread.start()
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)

    def _on_att_changed(self, value):
        """Like the manual's up/down keys: a change applies at once while running."""
        if self._worker is not None:
            self._worker.update_att(int(value))
            self._status.setText(f"ATT {int(value)} applies from the next reading.")

    def _on_clear(self):
        """Manual F7 (Reset): erase the display."""
        self._history = AdjustmentHistory()
        self._last_applied_att = None
        self.graph.set_history([])
        self.readings_table.setRowCount(0)
        self._current_intensity.setText("\u2014")
        self._state_label.setText("")
        self._average_intensity.setText("Average \u2014")
        self._count_label.setText(f"Readings 0 / {ATT_ADJUSTMENT_MAX_READINGS}")
        self.accept_button.setEnabled(False)

    def _on_stop(self):
        if self._worker is not None:
            self._worker.stop()
            self.stop_button.setEnabled(False)
            self.stop_button.setText("Stopping...")
            self._status.setText("Stopping after the current reading...")

    def _on_accept(self):
        channel = self._measured_channel
        if not channel or not self._history.readings:
            return
        if self._worker is not None:
            self._worker.stop()
        session = get_session()
        try:
            accepted_att = self._last_applied_att
            if accepted_att is None:
                return
            save_group_att(session, self.group_id, channel, accepted_att)
        finally:
            session.close()
        channel["att_value"] = accepted_att
        for index in range(self.channel_combo.count()):
            data = self.channel_combo.itemData(index)
            if isinstance(data, dict) and data.get("itg") == channel.get("itg"):
                data["att_value"] = accepted_att
                self.channel_combo.setItemData(index, data)
        self.accept_button.setEnabled(False)
        self._status.setText(f"Accepted ATT {accepted_att} for {channel['ele']}.")

    def _on_reading(self, reading):
        self._cycle_start = None
        self._progress.setValue(100)
        self._progress.setFormat("Reading done  100%")
        self._history.readings.append(reading)
        if (
            not self._history.att_markers
            or self._history.att_markers[-1][1] != reading.att_value
        ):
            self._history.att_markers.append((reading.timestamp, reading.att_value))
        self._last_applied_att = reading.att_value
        self.accept_button.setEnabled(True)
        graph_history = [
            (item.timestamp, item.intensity, item.att_value)
            for item in self._history.readings
        ]
        self.graph.set_history(graph_history)
        state, state_text = classify_intensity(reading.intensity)
        row = self.readings_table.rowCount()
        self.readings_table.insertRow(row)
        values = [
            time.strftime("%H:%M:%S", time.localtime(reading.timestamp)),
            str(reading.att_value),
            f"{reading.intensity:.4f}",
            state_text,
        ]
        for col, value in enumerate(values):
            self.readings_table.setItem(row, col, QTableWidgetItem(value))
        self.readings_table.scrollToBottom()
        color = STATE_COLORS[state]
        self._current_intensity.setText(f"{reading.intensity:.3f}")
        self._current_intensity.setStyleSheet(f"font:bold 30pt Arial;color:{color};")
        self._state_label.setText(state_text)
        self._state_label.setStyleSheet(f"font:bold 10pt Arial;color:{color};")
        average = sum(item.intensity for item in self._history.readings) / len(self._history.readings)
        self._average_intensity.setText(f"Average {average:.3f}")
        count = len(self._history.readings)
        self._count_label.setText(f"Readings {count} / {ATT_ADJUSTMENT_MAX_READINGS}")
        if count >= ATT_ADJUSTMENT_MAX_READINGS and self._worker is not None:
            # Manual section 6 step 9: the emission stops when the display is full.
            self._worker.stop()
            self._status.setText("Display full - measurement stopped. Clear to start again.")

    def _on_worker_failed(self, message):
        self._status.setText(f"Measurement failed: {message}")
        self.accept_button.setEnabled(False)
        self._show_warning(message)

    def _on_worker_finished(self):
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(1000)
            self._thread.deleteLater()
        if self._worker is not None:
            self._worker.deleteLater()
        self._thread = None
        self._worker = None
        self.start_button.setEnabled(bool(self._context.get("channels")))
        self.channel_combo.setEnabled(bool(self._context.get("channels")))
        self.stop_button.setEnabled(False)
        self.stop_button.setText("Stop")
        self._progress_timer.stop()
        self._reset_progress()

    def _reset_progress(self):
        self._cycle_start = None
        self._phase_name = ""
        self._progress.setValue(0)
        self._progress.setFormat("Idle")

    def _on_phase(self, name):
        """The worker moved to the next step of a reading."""
        if name == PHASE_SET_ATT:
            self._cycle_start = time.monotonic()
        self._phase_name = name
        self._tick_progress()

    def _tick_progress(self):
        if self._cycle_start is None:
            return
        elapsed_ms = (time.monotonic() - self._cycle_start) * 1000
        percent = min(99, int(elapsed_ms * 100 / self._cycle_total_ms))
        self._progress.setValue(percent)
        self._progress.setFormat(f"{self._phase_name}...  {percent}%")

    def _show_warning(self, text):
        QMessageBox.warning(self, "Attenuator Adjustment", text)

    def closeEvent(self, event):
        self.shutdown_for_navigation()
        event.accept()

    def shutdown_for_navigation(self):
        """Stop hardware work before the main window replaces this page."""
        if self._worker is not None:
            self._worker.stop()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
