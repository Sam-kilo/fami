"""Quiet, short synthesized sound cues controlled by the app's sound setting."""

import logging
import math
import struct
import wave
from pathlib import Path

from PySide6.QtCore import QStandardPaths, QUrl
from PySide6.QtWidgets import QApplication

logger = logging.getLogger(__name__)

TONES = {
    "pet": ((740, 0.075), (988, 0.09)),
    "catch": ((659, 0.06), (880, 0.075)),
    "win": ((587, 0.075), (740, 0.075), (988, 0.11)),
}


class SoundEffects:
    def __init__(self):
        self._effects = {}
        try:
            from PySide6.QtMultimedia import QSoundEffect
        except ImportError:
            logger.warning("Qt Multimedia is unavailable; soft sound effects are disabled")
            return

        cache_root = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.CacheLocation
        )
        if not cache_root:
            logger.warning("Qt did not provide a sound cache directory; sounds are disabled")
            return
        sound_directory = Path(cache_root) / "generated-sounds"
        try:
            sound_directory.mkdir(parents=True, exist_ok=True)
            for name, notes in TONES.items():
                source = sound_directory / f"{name}.wav"
                if not source.exists():
                    _write_tone(source, notes)
                effect = QSoundEffect(QApplication.instance())
                effect.setLoopCount(1)
                effect.setVolume(0.14)
                effect.setSource(QUrl.fromLocalFile(str(source)))
                effect.statusChanged.connect(
                    lambda effect=effect, path=source: self._log_status(effect, path)
                )
                self._effects[name] = effect
        except OSError:
            logger.exception("Could not prepare optional sound effects")
            self._effects.clear()

    def play(self, name: str, enabled: bool) -> None:
        effect = self._effects.get(name)
        if enabled and effect is not None:
            effect.play()

    def stop_all(self) -> None:
        for effect in self._effects.values():
            effect.stop()

    @staticmethod
    def _log_status(effect, path: Path) -> None:
        from PySide6.QtMultimedia import QSoundEffect

        if effect.status() == QSoundEffect.Status.Error:
            logger.warning("Could not load optional sound effect %s", path)


def _write_tone(path: Path, notes: tuple[tuple[int, float], ...]) -> None:
    sample_rate = 22_050
    frames = []
    for frequency, duration in notes:
        sample_count = int(sample_rate * duration)
        for index in range(sample_count):
            envelope = min(1.0, index / 180.0, (sample_count - index) / 300.0)
            sample = int(3_200 * max(0.0, envelope) * math.sin(
                2.0 * math.pi * frequency * index / sample_rate
            ))
            frames.append(struct.pack("<h", sample))
        frames.extend([b"\x00\x00"] * int(sample_rate * 0.012))

    with wave.open(str(path), "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(sample_rate)
        audio_file.writeframes(b"".join(frames))
