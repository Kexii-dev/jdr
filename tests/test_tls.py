import ipaddress
from pathlib import Path

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.store import InMemoryEventStore
from jdr.main import create_app
from jdr.tls import ensure_certificate


def test_certificat_local_cree_puis_reutilise(tmp_path: Path) -> None:
    cert, key = ensure_certificate(tmp_path, ["192.168.1.20", "", "salon.local"])
    assert key.stat().st_mode & 0o777 == 0o600
    san = x509.load_pem_x509_certificate(cert.read_bytes()).extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    )
    assert ipaddress.ip_address("192.168.1.20") in san.value.get_values_for_type(x509.IPAddress)
    assert {"localhost", "salon.local"} <= set(san.value.get_values_for_type(x509.DNSName))
    first = cert.read_bytes()
    assert ensure_certificate(tmp_path, ["salon.local", "192.168.1.20"])[0].read_bytes() == first
    assert ensure_certificate(tmp_path, ["10.0.0.5"])[0].read_bytes() != first


def test_les_ecrans_connaissent_le_port_https() -> None:
    def info(**kw: object) -> object:
        settings = Settings(store="memory", secret_key="t", gm="off", **kw)  # type: ignore[arg-type]
        return TestClient(create_app(settings, InMemoryEventStore())).get("/api/server").json()

    assert info(voice_model="/nulle/part.onnx") == {"https_port": None, "voice": False}
    assert info(https_port=8443, voice_model="/nulle/part.onnx")["https_port"] == 8443  # type: ignore[index]


def test_liste_d_hotes_depuis_docker_compose(monkeypatch: pytest.MonkeyPatch) -> None:
    mp = monkeypatch
    mp.setenv("JDR_HTTPS_HOSTS", '[""]')
    assert Settings().https_hosts == [""]
    mp.setenv("JDR_HTTPS_HOSTS", '["192.168.1.20"]')
    assert Settings().https_hosts == ["192.168.1.20"]
