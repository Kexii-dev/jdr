"""Certificat local pour servir le salon en https sur le réseau de la maison.

Les navigateurs n'autorisent la dictée (et le micro) que sur une page
sécurisée. Il n'y a pas d'autorité de certification sur un réseau local :
on fabrique donc un certificat auto-signé, gardé d'un démarrage à l'autre.
Chaque téléphone affiche un avertissement la première fois ; il suffit de
l'accepter.
"""

import datetime as dt
import ipaddress
import json
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

VALIDITY = dt.timedelta(days=825)


def local_addresses() -> list[str]:
    """Adresses de cette machine : localhost, nom d'hôte, IP de sortie."""
    names = {"localhost", "127.0.0.1", socket.gethostname()}
    try:
        # Aucune donnée n'est envoyée : connect() sur UDP choisit juste l'interface.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            names.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(names)


def _san(hosts: list[str]) -> x509.SubjectAlternativeName:
    entries: list[x509.GeneralName] = []
    for host in hosts:
        try:
            entries.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            entries.append(x509.DNSName(host))
    return x509.SubjectAlternativeName(entries)


def ensure_certificate(folder: Path, extra_hosts: list[str]) -> tuple[Path, Path]:
    """Renvoie (certificat, clé), créés ou refaits si les adresses ont changé."""
    folder.mkdir(parents=True, exist_ok=True)
    cert, key, meta = folder / "jdr.crt", folder / "jdr.key", folder / "hosts.json"
    hosts = sorted(set(local_addresses()) | {h.strip() for h in extra_hosts if h.strip()})
    fresh = cert.exists() and key.exists() and meta.exists()
    if fresh and json.loads(meta.read_text()) == hosts:
        return cert, key

    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "JDR (réseau local)")])
    now = dt.datetime.now(dt.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + VALIDITY)
        .add_extension(_san(hosts), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(private, hashes.SHA256())
    )
    key.write_bytes(
        private.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    key.chmod(0o600)
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    meta.write_text(json.dumps(hosts))
    return cert, key
