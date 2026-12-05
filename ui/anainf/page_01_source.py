"""
SpectraSoft — Page 1: Analytical Condition

This page defines the physical parameters for the excitation source and the
sequence of the burn process for an analytical group.

Fields (manual 5.4, Figure 5):
- Purge: Argon flush time, entered in x0.1 sec
- SEQ1/SEQ2/SEQ3 Source: Spark type for each sequence (dropdown from Source Codes)
- SEQ1/SEQ2/SEQ3 Preburn: Pre-spark time to homogenize sample, x0.1 sec
- SEQ1/SEQ2/SEQ3 Integ: Integration/measurement window, x0.1 sec
- Clean Source: Spark type for cleaning (dropdown from Source Codes)
- Clean: Cleaning spark time, x0.1 sec

Stored values stay in x0.1 sec units; core/hardware/page1_timing.py converts
them to real time for the burn sequence and ATT adjustment.

Rules:
- Purge applies only to SEQ1 (SEQ2 and SEQ3 are read-only)
- Clean applies only to Clean column (SEQ1-3 are read-only)
- Preburn and Integ are editable for SEQ1, SEQ2, SEQ3
- Source is editable for SEQ1, SEQ2, SEQ3, and Clean
- All values are stored in the page_01_source JSON field

Source codes (hex, from the Source Codes table, manual 11.6):
  - 9: Normal Spark (standard for most elements)
  - 8: Combined Spark (for trace elements like P, S)
  - F: Oscillation Spark (for gray cast iron)
  - A: High Power Spark (for carbon in steel)
  - C: Cleaning Spark (reverse polarity cleaning)
  - 0: Fatigue Lamp

Saved JSON example:
{
    "purge_seq1": "30",
    "source_seq1": "9: Normal Spark",
    "source_seq2": "A: High Power Spark",
    "source_seq3": "0: Fatigue Lamp",
    "source_clean": "C: Cleaning Spark",
    "preburn_seq1": "30",
    "preburn_seq2": "10",
    "preburn_seq3": "0",
    "integ_seq1": "40",
    "integ_seq2": "30",
    "integ_seq3": "0",
    "clean_value": "0"
}
"""


from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QComboBox, QPushButton,
    QFrame, QMessageBox, QScrollArea, QSizePolicy
)
from PyQt6.QtCore import Qt

from core.hardware.page1_timing import PAGE1_TIME_UNIT_LABEL
from core.persistence.database import get_session
from core.persistence.models import AnalyticalGroup, SourceCode


def _load_source_options() -> list:
    session = get_session()
    try:
        rows = session.query(SourceCode).order_by(SourceCode.entry_no).all()
        opts = []
        for r in rows:
            if r.name and r.name.strip():
                opts.append(f"{format(r.entry_no, 'X')}: {r.name.strip()}")
        return opts if opts else ["(no sources defined)"]
    finally:
        session.close()


def _source_token(selection) -> str:
    """Hex code part of a dropdown entry like '9: Normal Spark'."""
    return str(selection).split(":", 1)[0].strip().upper()


TIME_FIELD_NAMES = (
    "Purge",
    "SEQ1 Preburn", "SEQ2 Preburn", "SEQ3 Preburn",
    "SEQ1 Integ.", "SEQ2 Integ.", "SEQ3 Integ.",
    "Clean",
)


def invalid_time_fields(values) -> list:
    """Names of time cells that are not a whole number of 0.1 sec (0 or more)."""
    return [
        name for name, text in zip(TIME_FIELD_NAMES, values)
        if not str(text).strip().isdigit()
    ]


class SourceConditionPage(QWidget):
    def __init__(self, main_window, group_id: int, group_name: str):
        super().__init__()
        self.main_window = main_window
        self.group_id = group_id
        self.group_name = group_name

        self.setAutoFillBackground(True)
        p = self.palette()
        p.setColor(self.backgroundRole(), Qt.GlobalColor.lightGray)
        self.setPalette(p)

        self._source_opts = _load_source_options()
        self._build_ui()
        self._load()

    # UI Construction
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Title Bar ──────────────────────────────────────────────────────
        bar = QLabel(f"Analytical Condition - {self.group_name}")
        bar.setFixedHeight(24)
        bar.setContentsMargins(12, 0, 0, 0)
        bar.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        bar.setStyleSheet(
            "background:#5c9bd5;"
            "color:white;"
            "font:bold 10pt Arial;"
        )
        root.addWidget(bar)

        # ── Outer Frame ──────────────────────────────────────────────────
        outer = QFrame()
        outer.setFrameShape(QFrame.Shape.Box)
        outer.setFrameShadow(QFrame.Shadow.Sunken)
        outer.setLineWidth(2)
        outer.setStyleSheet("background:white;")
        root.addWidget(outer, stretch=1)

        ol = QVBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("border:none;")
        ol.addWidget(scroll)

        inner = QWidget()
        inner.setAutoFillBackground(True)
        ip = inner.palette()
        ip.setColor(inner.backgroundRole(), Qt.GlobalColor.lightGray)
        inner.setPalette(ip)
        scroll.setWidget(inner)

        ml = QVBoxLayout(inner)
        ml.setContentsMargins(20, 16, 20, 12)
        ml.setSpacing(8)

        # ── Table Title ──────────────────────────────────────────────────
        title = QLabel("SEQUENCE PARAMETERS")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "QLabel{"
            "background:#d4d0c8;"
            "color:black;"
            "font:bold 10pt Arial;"
            "border:1px solid #888888;"
            "padding:3px 0px;"
            "}"
        )
        ml.addWidget(title)

        # ── Excel-Style Table ───────────────────────────────────────────
        # Main table frame - flat border
        table = QFrame()
        # Set size policy to prevent the grid from expanding and creating gaps
        table.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        table.setStyleSheet(
            "QFrame{"
            "background:white;"
            "border:1px solid #888888;"
            "}"
        )
        table.setFixedHeight(182)
        self.sequence_table = table

        grid = QGridLayout(table)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)

        # Column Sizes 
        col_label = 70       # Row labels
        col_seq = 165        # Each sequence column
        col_unit = 70        # Unit column
        row_h = 30

        # Helper: Blue Header Label
        def hdr(text, w=col_seq):
            lbl = QLabel(text)
            lbl.setFixedSize(w, row_h)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                "QLabel{"
                "background:#0078d7;"
                "color:white;"
                "font:bold 9pt Arial;"
                "border:1px solid #888888;"
                "padding:1px 2px;"
                "}"
            )
            return lbl

        # Helper: Blue Top-Left Corner
        def corner():
            lbl = QLabel("")
            lbl.setFixedSize(col_label, row_h)
            lbl.setStyleSheet(
                "QLabel{"
                "background:#0078d7;"
                "border:1px solid #888888;"
                "}"
            )
            return lbl

        # Helper: Row Label
        def row_lbl(text):
            lbl = QLabel(text)
            lbl.setFixedSize(col_label, row_h)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lbl.setStyleSheet(
                "QLabel{"
                "background:#d4d0c8;"
                "color:black;"
                "font:9pt Arial;"
                "border:1px solid #888888;"
                "padding:0px 4px;"
                "}"
            )
            return lbl

        # Helper: Unit Label
        def unit(text):
            lbl = QLabel(text)
            lbl.setFixedSize(col_unit, row_h)
            lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            lbl.setStyleSheet(
                "QLabel{"
                "background:#d4d0c8;"
                "color:black;"
                "font:9pt Arial;"
                "border:1px solid #888888;"
                "padding:0px 2px;"
                "}"
            )
            return lbl

        # Helper: Editable Cell
        def edit(default=""):
            e = QLineEdit(str(default))
            e.setFixedSize(col_seq, row_h)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e.setStyleSheet(
                "QLineEdit{"
                "background:white;"
                "color:black;"
                "border:1px solid #888888;"
                "font:9pt Arial;"
                "padding:0px 2px;"
                "}"
            )
            return e

        # Helper: Read-Only Cell
        def ro():
            e = QLineEdit("")
            e.setFixedSize(col_seq, row_h)
            e.setReadOnly(True)
            e.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e.setStyleSheet(
                "QLineEdit{"
                "background:#f0ece4;"
                "color:#999999;"
                "border:1px solid #888888;"
                "font:9pt Arial;"
                "padding:0px 2px;"
                "}"
            )
            return e

        # Helper: Combobox
        def cmb(opts):
            c = QComboBox()
            c.addItems(opts)
            c.setFixedSize(col_seq, row_h)

            # Minimal styling to keep native functionality while enforcing colors
            c.setStyleSheet("""
                QComboBox {
                    background: white;
                    color: black;
                    border: 1px solid #888;
                    padding-left: 4px;
                }
                QComboBox QAbstractItemView {
                    background: white;
                    color: black;
                    selection-background-color: #0078d7;
                    selection-color: white;
                }
            """)
            return c
        
        # ROW 0: Headers (all blue)
        grid.addWidget(corner(), 0, 0)           # Top-left corner - blue
        grid.addWidget(hdr("SEQ1"), 0, 1)
        grid.addWidget(hdr("SEQ2"), 0, 2)
        grid.addWidget(hdr("SEQ3"), 0, 3)
        grid.addWidget(hdr("CLEAN"), 0, 4)
        grid.addWidget(unit(""), 0, 5)

        # ROW 1: Purge
        grid.addWidget(row_lbl("Purge"), 1, 0)
        self._purge = edit("0")
        grid.addWidget(self._purge, 1, 1)
        grid.addWidget(ro(), 1, 2)
        grid.addWidget(ro(), 1, 3)
        grid.addWidget(ro(), 1, 4)
        grid.addWidget(unit(PAGE1_TIME_UNIT_LABEL), 1, 5)

        # ROW 2: Source
        grid.addWidget(row_lbl("Source"), 2, 0)
        self._src1 = cmb(self._source_opts)
        self._src2 = cmb(self._source_opts)
        self._src3 = cmb(self._source_opts)
        self._srcc = cmb(self._source_opts)
        grid.addWidget(self._src1, 2, 1)
        grid.addWidget(self._src2, 2, 2)
        grid.addWidget(self._src3, 2, 3)
        grid.addWidget(self._srcc, 2, 4)
        grid.addWidget(unit(""), 2, 5)

        # ROW 3: Preburn
        grid.addWidget(row_lbl("Preburn"), 3, 0)
        self._pb1 = edit("0")
        self._pb2 = edit("0")
        self._pb3 = edit("0")
        grid.addWidget(self._pb1, 3, 1)
        grid.addWidget(self._pb2, 3, 2)
        grid.addWidget(self._pb3, 3, 3)
        grid.addWidget(ro(), 3, 4)
        grid.addWidget(unit(PAGE1_TIME_UNIT_LABEL), 3, 5)

        # ROW 4: Integ
        grid.addWidget(row_lbl("Integ."), 4, 0)
        self._ig1 = edit("0")
        self._ig2 = edit("0")
        self._ig3 = edit("0")
        grid.addWidget(self._ig1, 4, 1)
        grid.addWidget(self._ig2, 4, 2)
        grid.addWidget(self._ig3, 4, 3)
        grid.addWidget(ro(), 4, 4)
        grid.addWidget(unit(PAGE1_TIME_UNIT_LABEL), 4, 5)

        # ROW 5: Clean
        grid.addWidget(row_lbl("Clean"), 5, 0)
        grid.addWidget(ro(), 5, 1)
        grid.addWidget(ro(), 5, 2)
        grid.addWidget(ro(), 5, 3)
        self._clean = edit("0")
        grid.addWidget(self._clean, 5, 4)
        grid.addWidget(unit(PAGE1_TIME_UNIT_LABEL), 5, 5)

        # Wrap the table in a horizontal layout to prevent it from stretching
        table_wrapper = QHBoxLayout()
        table_wrapper.addStretch()
        table_wrapper.addWidget(table)
        table_wrapper.addStretch()  
        
        ml.addLayout(table_wrapper)
        ml.addStretch()

        # ── Bottom Nav ──────────────────────────────────────────────────
        btn_bar = QWidget()
        btn_bar.setAutoFillBackground(True)
        bbp = btn_bar.palette()
        bbp.setColor(btn_bar.backgroundRole(), Qt.GlobalColor.lightGray)
        btn_bar.setPalette(bbp)

        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(12, 4, 12, 8)
        bbl.setSpacing(4)

        btn_style = (
            "QPushButton{"
            "background:#d4d0c8;"
            "color:black;"
            "border:2px outset #aaaaaa;"
            "font:9pt Arial;"
            "padding:4px 12px;"
            "min-width:60px;"
            "}"
            "QPushButton:pressed{"
            "border:2px inset #888888;"
            "}"
        )

        for txt, slot in [
            ("OK", self._on_ok),
            ("Next", self._on_next),
            ("Pre.", self._on_pre),
            ("Print", self._on_print),
        ]:
            b = QPushButton(txt)
            b.setStyleSheet(btn_style)
            b.clicked.connect(slot)
            bbl.addWidget(b)

        bbl.addStretch()

        canc = QPushButton("Cancel")
        canc.setStyleSheet(btn_style)
        canc.clicked.connect(self._on_cancel)
        bbl.addWidget(canc)

        root.addWidget(btn_bar)

    # Data

    def _collect(self):
        return {
            "purge_seq1": self._purge.text(),
            "source_seq1": self._src1.currentText(),
            "source_seq2": self._src2.currentText(),
            "source_seq3": self._src3.currentText(),
            "source_clean": self._srcc.currentText(),
            "preburn_seq1": self._pb1.text(),
            "preburn_seq2": self._pb2.text(),
            "preburn_seq3": self._pb3.text(),
            "integ_seq1": self._ig1.text(),
            "integ_seq2": self._ig2.text(),
            "integ_seq3": self._ig3.text(),
            "clean_value": self._clean.text(),
        }

    def _apply(self, d):
        if not d:
            return
        self._purge.setText(d.get("purge_seq1", "0"))
        self._pb1.setText(d.get("preburn_seq1", "0"))
        self._pb2.setText(d.get("preburn_seq2", "0"))
        self._pb3.setText(d.get("preburn_seq3", "0"))
        self._ig1.setText(d.get("integ_seq1", "0"))
        self._ig2.setText(d.get("integ_seq2", "0"))
        self._ig3.setText(d.get("integ_seq3", "0"))
        self._clean.setText(d.get("clean_value", "0"))

        for combo_w, key in [
            (self._src1, "source_seq1"),
            (self._src2, "source_seq2"),
            (self._src3, "source_seq3"),
            (self._srcc, "source_clean"),
        ]:
            saved = _source_token(d.get(key, ""))
            for i in range(combo_w.count()):
                if _source_token(combo_w.itemText(i)) == saved:
                    combo_w.setCurrentIndex(i)
                    break

    def _time_values(self):
        return [
            self._purge.text(),
            self._pb1.text(), self._pb2.text(), self._pb3.text(),
            self._ig1.text(), self._ig2.text(), self._ig3.text(),
            self._clean.text(),
        ]

    def _validate(self) -> bool:
        bad = invalid_time_fields(self._time_values())
        if not bad:
            return True
        QMessageBox.warning(
            self,
            "Invalid time",
            "Enter a whole number (x0.1 sec, 0 or more) in: " + ", ".join(bad) + ".",
        )
        return False

    def _save(self):
        session = get_session()
        try:
            g = session.get(AnalyticalGroup, self.group_id)
            if g:
                g.page_01_source = self._collect()
                session.commit()
        finally:
            session.close()

    def _load(self):
        session = get_session()
        try:
            g = session.get(AnalyticalGroup, self.group_id)
            if g and g.page_01_source:
                self._apply(g.page_01_source)
        finally:
            session.close()

    # Buttons
    def _on_ok(self):
        if not self._validate():
            return
        self._save()
        QMessageBox.information(self, "Saved", "Settings saved successfully.")

    def _on_next(self):
        if not self._validate():
            return
        self._save()
        from ui.anainf.page_03_channel import ChannelPage
        self.main_window.set_right_widget(
            ChannelPage(self.main_window, self.group_id, self.group_name)
        )

    def _on_pre(self):
        if not self._validate():
            return
        self._save()
        self.main_window._show_home_content()

    def _on_print(self):
        QMessageBox.information(self, "Print", "Print coming soon.")

    def _on_cancel(self):
        if QMessageBox.question(
            self,
            "Cancel",
            "Discard changes?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        ) == QMessageBox.StandardButton.Yes:
            self.main_window._show_home_content()
