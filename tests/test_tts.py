import wave
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.store import InMemoryEventStore
from jdr.main import create_app
from jdr.tts import Narrator


class FakeVoice:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def synthesize_wav(self, text: str, wav_file: wave.Wave_write, **kw: Any) -> None:
        self.texts.append(text)
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(22050)
        wav_file.writeframes(b"\0\0" * 100)


def narrator(tmp_path: Path, voice: FakeVoice) -> Narrator:
    model = tmp_path / "voix.onnx"
    model.write_bytes(b"x")
    return Narrator(model, loader=lambda _p: voice)


def test_la_voix_est_fabriquee_une_fois_par_texte(tmp_path: Path) -> None:
    voice = FakeVoice()
    n = narrator(tmp_path, voice)
    first = n.speak("La pluie  cingle\nles pierres.")
    assert first.startswith(b"RIFF") and n.speak("La pluie cingle les pierres.") == first
    assert voice.texts == ["La pluie cingle les pierres."]


def test_la_tv_recoit_le_son(tmp_path: Path) -> None:
    settings = Settings(store="memory", secret_key="t", gm="off")
    app = create_app(settings, InMemoryEventStore(), narrator=narrator(tmp_path, FakeVoice()))
    c = TestClient(app)
    assert c.get("/api/server").json()["voice"] is True
    r = c.post("/api/tts", json={"text": "Bienvenue à Brumeval."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert c.post("/api/tts", json={"text": ""}).status_code == 422

    silent = create_app(settings, InMemoryEventStore(), narrator=Narrator(tmp_path / "absent"))
    assert TestClient(silent).post("/api/tts", json={"text": "x"}).status_code == 503


def test_vraie_voix_piper_si_installee() -> None:
    import pytest

    model = Path("/tmp/voices/fr_FR-tom-medium.onnx")
    if not model.is_file():
        pytest.skip("voix Piper non téléchargée")
    audio = Narrator(model).speak("Bonjour, aventuriers.")
    assert audio.startswith(b"RIFF") and len(audio) > 10_000
