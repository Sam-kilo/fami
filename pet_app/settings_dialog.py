"""Simple preferences dialog for the pet."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QSlider,
    QVBoxLayout,
)

from pet_app import startup
from pet_app.cursor_control import supported as cursor_control_supported


class SettingsDialog(QDialog):
    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Bunny Settings")
        self.setMinimumWidth(280)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Pet size"))
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(80, 140)
        self.size_slider.setValue(settings["pet_size"])
        self.size_slider.setTickInterval(10)
        self.size_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        layout.addWidget(self.size_slider)

        self.landing_squash_checkbox = QCheckBox("Landing squash and stretch")
        self.landing_squash_checkbox.setChecked(
            settings.get("landing_squash_enabled", True)
        )
        layout.addWidget(self.landing_squash_checkbox)

        self.startup_checkbox = QCheckBox("Launch on startup")
        self.startup_checkbox.setChecked(startup.is_enabled())
        self.startup_checkbox.setEnabled(startup.supported())
        if not startup.supported():
            self.startup_checkbox.setToolTip(
                "Available on Windows and macOS."
            )
        layout.addWidget(self.startup_checkbox)

        self.cursor_stealing_checkbox = QCheckBox("Playfully steal the cursor")
        self.cursor_stealing_checkbox.setChecked(
            settings.get("cursor_stealing_enabled", False)
        )
        self.cursor_stealing_checkbox.setEnabled(cursor_control_supported())
        if not cursor_control_supported():
            self.cursor_stealing_checkbox.setToolTip(
                "Available on Windows and macOS."
            )
        layout.addWidget(self.cursor_stealing_checkbox)

        self.sound_checkbox = QCheckBox("Sound on")
        self.sound_checkbox.setChecked(settings["sound_enabled"])
        layout.addWidget(self.sound_checkbox)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> dict:
        return {
            "pet_size": self.size_slider.value(),
            "landing_squash_enabled": self.landing_squash_checkbox.isChecked(),
            "sound_enabled": self.sound_checkbox.isChecked(),
            "launch_on_startup": self.startup_checkbox.isChecked(),
            "cursor_stealing_enabled": self.cursor_stealing_checkbox.isChecked(),
        }
