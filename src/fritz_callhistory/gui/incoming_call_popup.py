"""Immer-im-Vordergrund-Fenster für eingehende Anrufe, ergänzend zum
Tray-Toast in gui/main_window.py's _on_ring() (der von manchen Fensterman-
agern/Betriebssystemen unterdrückt oder zu schnell wieder ausgeblendet
wird). Zeigt als Klingel-Karte Name/Nummer/Notizen und bietet optional eine
"Kontakt anzeigen"-Aktion; reine Anzeige, es gibt keine Annehmen-Aktion.
Lebenszyklus (wann geschlossen wird) steuert main_window.py komplett von
aussen über CONNECT/DISCONNECT."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from fritz_callhistory.gui import theme

_ICON_SIZE = 20
_CIRCLE = 40
_WIDTH = 340


class IncomingCallPopup(QWidget):
    open_contact_requested = Signal(str)  # Personenschlüssel (siehe sync.history.person_key_of)

    def __init__(
        self,
        connection_id: str,
        title: str,
        subtitle: str,
        notes: str | None,
        person_key: str | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Eingehender Anruf")
        # Aussehen (Karte, Kreis, Schriften) kommt aus dem Theme (#ringCard).
        self.setObjectName("ringCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(_WIDTH)

        self.connection_id = connection_id

        self._icon_label = QLabel()
        self._icon_label.setObjectName("ringIcon")
        self._icon_label.setFixedSize(_CIRCLE, _CIRCLE)
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._apply_icon()
        theme.signals.changed.connect(self._apply_icon)

        headline = QLabel("Eingehender Anruf")
        theme.set_role(headline, "small")

        title_label = QLabel(title)
        title_label.setObjectName("ringName")
        title_label.setWordWrap(True)

        block = QVBoxLayout()
        block.setSpacing(2)
        block.addWidget(headline)
        block.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("ringNumber")
            block.addWidget(subtitle_label)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(self._icon_label, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(block, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        layout.addLayout(head)

        if notes:
            notes_label = QLabel(notes)
            notes_label.setWordWrap(True)
            theme.set_role(notes_label, "small")
            layout.addWidget(notes_label)

        button_row = QHBoxLayout()
        button_row.addStretch()
        if person_key is not None:
            show_contact_button = QPushButton("Kontakt anzeigen")
            show_contact_button.setProperty("variant", "primary")
            show_contact_button.clicked.connect(
                lambda: self._on_open_contact_clicked(person_key)
            )
            button_row.addWidget(show_contact_button)
        close_button = QPushButton("Schließen")
        close_button.setProperty("variant", "ghost")
        close_button.clicked.connect(self.close)
        button_row.addWidget(close_button)
        layout.addLayout(button_row)

    def _apply_icon(self) -> None:
        self._icon_label.setPixmap(theme.icon_pixmap("phone", "live", _ICON_SIZE))

    def _on_open_contact_clicked(self, person_key: str) -> None:
        self.open_contact_requested.emit(person_key)
        self.close()
