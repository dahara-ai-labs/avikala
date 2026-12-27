"""A local HTTPS server that stands in for the Hugging Face Hub, with a
certificate authority of the test's own, so that the download is tried over TLS
with its verification on."""

import ipaddress
import ssl
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


@dataclass
class Served:
    """What the server answers for one path."""

    body: bytes = b""
    status: int = 200
    location: str | None = None
    """Where it redirects to."""

    declared: int | None = None
    """The ``Content-Length`` it claims, when the connection is cut short of it."""

    raw: bytes | None = None
    """Written as it is, in place of an answer."""


@dataclass
class Hub:
    url: str
    context: ssl.SSLContext
    """Trusts the server's certificate authority, and verifies."""

    served: dict[str, Served] = field(default_factory=dict[str, Served])
    requests: list[str] = field(default_factory=list[str])
    seen: list[bool] = field(default_factory=list[bool])
    """What ``watch`` answered as each request arrived."""

    watch: Any = None


def _certificate(
    name: str,
    key: ec.EllipticCurvePrivateKey,
    issuer: str,
    signer: ec.EllipticCurvePrivateKey,
    *,
    ca: bool,
) -> x509.Certificate:
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer)]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(signer.public_key()),
            critical=False,
        )
    )
    if ca:
        usage = x509.KeyUsage(
            digital_signature=True,
            key_cert_sign=True,
            crl_sign=True,
            content_commitment=False,
            key_encipherment=False,
            data_encipherment=False,
            key_agreement=False,
            encipher_only=False,
            decipher_only=False,
        )
        builder = builder.add_extension(usage, critical=True)
    else:
        address = x509.IPAddress(ipaddress.ip_address("127.0.0.1"))
        builder = builder.add_extension(
            x509.SubjectAlternativeName([address]), critical=False
        ).add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
    return builder.sign(signer, hashes.SHA256())


def _pem(certificate: x509.Certificate) -> bytes:
    return certificate.public_bytes(serialization.Encoding.PEM)


@contextmanager
def hub(directory: Path) -> Generator[Hub]:
    """A server on 127.0.0.1 whose certificate only ``Hub.context`` trusts."""
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _certificate("test CA", ca_key, "test CA", ca_key, ca=True)
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = _certificate("127.0.0.1", key, "test CA", ca_key, ca=False)
    chain = directory / "server.pem"
    chain.write_bytes(
        _pem(leaf)
        + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(chain)
    context = ssl.create_default_context(cadata=_pem(ca).decode("ascii"))
    state: Hub

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            state.requests.append(self.path)
            if state.watch is not None:
                state.seen.append(state.watch())
            served = state.served.get(self.path, Served(status=404))
            if served.raw is not None:
                self.wfile.write(served.raw)
                self.close_connection = True
                return
            self.send_response(served.status)
            if served.location is not None:
                self.send_header("Location", served.location)
            length = len(served.body) if served.declared is None else served.declared
            self.send_header("Content-Length", str(length))
            self.end_headers()
            self.wfile.write(served.body)
            self.close_connection = True

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            """Quiet."""

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request: Any, client_address: Any) -> None:
            """A client that refuses the certificate, or goes away, is expected."""

    server = Server(("127.0.0.1", 0), Handler)
    server.socket = server_context.wrap_socket(server.socket, server_side=True)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
    thread.start()
    state = Hub(f"https://127.0.0.1:{server.server_address[1]}", context)
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
