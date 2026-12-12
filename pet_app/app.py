"""Application lifecycle, tray menu, stats, and preferences."""

import logging
import time

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtGui import QAction, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from pet_app import startup
from pet_app.cursor_stealer import CursorStealer
from pet_app.games import GAMES
from pet_app.pet_widget import PetWidget
from pet_app.settings_dialog import SettingsDialog
from pet_app.sound_effects import SoundEffects
from pet_app.sprites import resource_path
from pet_app.storage import DEFAULT_SETTINGS, load_data, save_data
from pet_app.toy import ToyWidget

logger = logging.getLogger(__name__)


class PetApplication:
    def __init__(self, application: QApplication):
        self.application = application
        self.state, self.settings = load_data()
        self._online_timer = QTimer()
        self._online_timer.setInterval(60_000)
        self._online_timer.timeout.connect(self._decay_stats)

        self.pet = PetWidget(
            self.settings.get("pet_size", DEFAULT_SETTINGS["pet_size"]),
            landing_squash_enabled=self.settings.get(
                "landing_squash_enabled",
                DEFAULT_SETTINGS["landing_squash_enabled"],
            ),
        )
        self.cursor_stealer = CursorStealer(parent=self.application)
        self.sound_effects = SoundEffects()
        self.toy: ToyWidget | None = None
        self._low_attention_seconds = 0
        self._last_pet_at = 0.0
        self._game_active = False
        self._attention_timer = QTimer(self.application)
        self._attention_timer.setInterval(1_000)
        self._attention_timer.timeout.connect(self._check_attention)
        self.pet.cursor_reached.connect(self.cursor_stealer.begin_stealing)
        self.pet.cursor_cancel_requested.connect(self.cursor_stealer.cancel)
        self.pet.petted.connect(self._on_petted)
        self.pet.context_menu_requested.connect(self._show_pet_context_menu)
        self.pet.toy_returned.connect(self._on_toy_returned)
        self.cursor_stealer.unavailable.connect(self._show_cursor_message)

        self.tray = QSystemTrayIcon(self._tray_icon(), self.application)
        self.tray.setToolTip("Fami Bunny")
        self.menu = QMenu()
        settings_action = QAction("Settings", self.menu)
        settings_action.triggered.connect(self.show_settings)
        quit_action = QAction("Quit", self.menu)
        quit_action.triggered.connect(self.quit)
        play_menu = self._create_game_menu(self.menu)
        toss_action = QAction("Toss a ball", self.menu)
        toss_action.triggered.connect(self.throw_toy)
        self.stats_action = QAction(self.menu)
        self.stats_action.setEnabled(False)
        self.menu.addAction(self.stats_action)
        self.menu.addSeparator()
        self.menu.addAction(settings_action)
        self.menu.addSeparator()
        self.menu.addMenu(play_menu)
        self.menu.addAction(toss_action)
        self.menu.addSeparator()
        self.menu.addAction(quit_action)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_activated)
        self.application.aboutToQuit.connect(self.save)

    def start(self) -> None:
        self.pet.place_initially()
        self.tray.show()
        self._refresh_status()
        if not QSystemTrayIcon.isSystemTrayAvailable():
            logger.warning("No system tray is available; use the application process to quit.")
        self._online_timer.start()
        self._attention_timer.start()

    def _tray_icon(self) -> QIcon:
        icon_path = resource_path("assets/bunnypet.ico")
        if icon_path.is_file():
            icon = QIcon(str(icon_path))
            if not icon.isNull():
                return icon
            logger.warning("Could not load tray icon from %s; using the built-in icon", icon_path)

        pixmap = QPixmap(32, 32)
        pixmap.fill()
        pixmap.setDevicePixelRatio(1.0)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush("#fffdf8")
        painter.setPen("#d9cfc5")
        painter.drawEllipse(5, 10, 22, 19)
        painter.setPen("#51413f")
        painter.drawPoint(12, 19)
        painter.drawPoint(20, 19)
        painter.setPen("#f28a36")
        painter.drawLine(7, 12, 25, 12)
        painter.end()
        return QIcon(pixmap)

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_settings()

    def show_settings(self) -> None:
        try:
            dialog = SettingsDialog(self.settings)
        except OSError as error:
            logger.exception("Could not read startup preference")
            QMessageBox.critical(None, "Startup setting unavailable", str(error))
            return
        if dialog.exec() != SettingsDialog.DialogCode.Accepted:
            return
        updated = dialog.values()
        try:
            if startup.supported() and updated["launch_on_startup"] != startup.is_enabled():
                startup.set_enabled(updated["launch_on_startup"])
        except OSError as error:
            logger.exception("Could not update launch-on-startup preference")
            QMessageBox.critical(None, "Startup setting failed", str(error))
            return

        self.settings["pet_size"] = updated["pet_size"]
        self.settings["landing_squash_enabled"] = updated["landing_squash_enabled"]
        self.settings["sound_enabled"] = updated["sound_enabled"]
        self.settings["cursor_stealing_enabled"] = updated["cursor_stealing_enabled"]
        if not updated["sound_enabled"]:
            self.sound_effects.stop_all()
        if not updated["cursor_stealing_enabled"]:
            self.cursor_stealer.cancel()
        self.pet.set_landing_squash_enabled(updated["landing_squash_enabled"])
        self.pet.apply_size(updated["pet_size"])
        self.save()

    def _decay_stats(self) -> None:
        self.state.decay(60.0)
        self._refresh_status()

    def _refresh_status(self) -> None:
        self.stats_action.setText(
            f"Mood: {self.state.mood:.0f}  |  Affection: {self.state.affection:.0f}"
        )
        self.tray.setToolTip(
            f"Fami Bunny - Mood {self.state.mood:.0f}, "
            f"Affection {self.state.affection:.0f}"
        )

    def _check_attention(self) -> None:
        self.pet.set_attention_seeking(self.state.affection <= 45.0)
        if not self.settings.get("cursor_stealing_enabled", False):
            self._low_attention_seconds = 0
            return
        if self.pet.play_active or self._game_active:
            self._low_attention_seconds = 0
            return
        if self.state.affection > 35:
            self._low_attention_seconds = 0
            return
        self._low_attention_seconds += 1
        if (
            self._low_attention_seconds >= 120
            and self.cursor_stealer.can_start()
            and not self.pet.dragging
            and not self.pet._falling
            and not self.pet.play_active
            and not self._game_active
        ):
            self.cursor_stealer.start(self.pet)

    def _on_petted(self) -> None:
        now = time.monotonic()
        if now - self._last_pet_at < 1.5:
            return
        self._last_pet_at = now
        self._low_attention_seconds = 0
        self.state.reward(mood=3.0, affection=4.0)
        self.pet.react_happily()
        self.pet.set_attention_seeking(self.state.affection <= 45.0)
        self._play_sound("pet")
        self._refresh_status()
        self.save()

    def throw_toy(self) -> None:
        if self.cursor_stealer.active:
            self.cursor_stealer.cancel()
        if self.toy is None:
            self.toy = ToyWidget(
                self.pet.window_provider,
                sprites=self.pet.sprite_library,
            )
            self.toy.thrown.connect(self._on_toy_thrown)
        elif self.toy.isVisible() and not self.toy.is_settled:
            return
        self.toy.place_at(self._toy_spawn_center())

    def _on_toy_thrown(self, _position: QPoint) -> None:
        if self.toy is not None:
            self.pet.begin_toy_chase(self.toy)

    def _on_toy_returned(self) -> None:
        self._low_attention_seconds = 0
        self.state.reward(mood=7.0)
        if self.toy is not None:
            self.toy.place_at(self._toy_spawn_center())
        self._play_sound("catch")
        self._refresh_status()
        self.save()

    def _toy_spawn_center(self) -> QPoint:
        return QPoint(
            round(
                self.pet.position_x
                + self.pet.width_px / 2.0
                + self.pet.direction * (self.pet.width_px / 2.0 + 24)
            ),
            round(self.pet.position_y + self.pet.height_px - 12),
        )

    def _create_game_menu(self, parent) -> QMenu:
        menu = QMenu("Mini-games", parent)
        for game_type in GAMES:
            action = QAction(game_type.MENU_TITLE, menu)
            action.triggered.connect(
                lambda _checked=False, selected=game_type: self.launch_game(selected)
            )
            menu.addAction(action)
        return menu

    def _show_pet_context_menu(self, position: QPoint) -> None:
        menu = QMenu()
        toss_action = QAction("Toss a ball", menu)
        toss_action.triggered.connect(self.throw_toy)
        menu.addAction(toss_action)
        menu.addMenu(self._create_game_menu(menu))
        menu.exec(position)

    def launch_game(self, game_type) -> None:
        if self.cursor_stealer.active:
            self.cursor_stealer.cancel()
        game = game_type(sprites=self.pet.sprite_library)
        game.completed.connect(self._on_game_completed)
        game.sound_requested.connect(self._play_sound)
        self._game_active = True
        try:
            game.exec()
        finally:
            self._game_active = False
            game.deleteLater()

    def _on_game_completed(self, won: bool) -> None:
        if not won:
            return
        self._low_attention_seconds = 0
        self.state.reward(mood=12.0, affection=10.0)
        self.pet.react_happily()
        self.pet.set_attention_seeking(self.state.affection <= 45.0)
        self._play_sound("win")
        self._refresh_status()
        self.save()

    def _play_sound(self, effect: str) -> None:
        self.sound_effects.play(effect, self.settings.get("sound_enabled", True))

    def _show_cursor_message(self, message: str) -> None:
        logger.warning("Cursor play unavailable: %s", message)
        self.tray.showMessage(
            "Cursor play unavailable",
            message,
            QSystemTrayIcon.MessageIcon.Information,
            10_000,
        )

    def save(self) -> None:
        save_data(self.state, self.settings)

    def quit(self) -> None:
        self.tray.hide()
        self.application.quit()
