"""Voix du maître du jeu, fabriquée par le serveur avec Piper.

Les navigateurs des Smart TV n'ont souvent aucune voix de synthèse : le
serveur fabrique donc le son (Piper, hors ligne, licence GPL-3.0) et la TV
se contente de le lire. Voix par défaut : fr_FR-tom-medium.
"""

import io
import threading
import wave
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

MAX_TEXT = 3000
CACHE_SIZE = 64


class Voice(Protocol):
    def synthesize_wav(self, text: str, wav_file: wave.Wave_write, **kw: Any) -> None: ...


def load_piper(model: Path) -> Voice:
    from piper_tts import PiperVoice, SynthesisConfig

    voice = PiperVoice.load(str(model))

    class _Piper:
        def synthesize_wav(self, text: str, wav_file: wave.Wave_write, **kw: Any) -> None:
            config = SynthesisConfig(sentence_silence=0.3)
            voice.synthesize_wav(text, wav_file, syn_config=config)

    return _Piper()


class Narrator:
    """Transforme un texte en WAV ; garde les derniers sons en mémoire."""

    def __init__(self, model: Path, loader: Callable[[Path], Voice] = load_piper) -> None:
        self.model = model
        self._loader = loader
        self._voice: Voice | None = None
        self._lock = threading.Lock()
        self._cache: OrderedDict[str, bytes] = OrderedDict()

    @property
    def available(self) -> bool:
        return self.model.is_file()

    def speak(self, text: str) -> bytes:
        text = " ".join(text.split())[:MAX_TEXT]
        with self._lock:
            if text in self._cache:
                self._cache.move_to_end(text)
                return self._cache[text]
            if self._voice is None:
                self._voice = self._loader(self.model)
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                self._voice.synthesize_wav(text, wav)
            audio = buffer.getvalue()
            self._cache[text] = audio
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return audio
