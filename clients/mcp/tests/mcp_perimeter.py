"""A stand-in for a target's perimeter: it refuses a request without the headers
it is told to require, then forwards to the target behind it. A test can have it
answer a request itself, lose an answer or delay one."""

import datetime
import ipaddress
import json
import ssl
import threading
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

# The headers that carry a credential, in any mode.
CREDENTIALS = ("authorization", "modal-key", "modal-secret")


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    # By name, in lower case.
    headers: Mapping[str, str]

    @property
    def credentials(self) -> dict[str, str]:
        return {k: v for k, v in self.headers.items() if k in CREDENTIALS}


@dataclass
class Rule:
    """What happens to the next requests of ``method`` whose path ends as
    ``suffix``: an answer of the perimeter's own, or the target's answer lost,
    late, or sent a byte at a time, ``drip`` seconds apart."""

    method: str
    suffix: str = ""
    status: int | None = None
    body: object = None
    headers: Mapping[str, str] = field(default_factory=dict[str, str])
    lose: bool = False
    delay: float = 0.0
    drip: float = 0.0
    times: int = 1


class Perimeter:
    def __init__(self, upstream: str, require: Mapping[str, str]) -> None:
        self.url = ""
        self.requests: list[Request] = []
        self.rules: list[Rule] = []
        self._upstream = upstream
        self._require = {name.lower(): value for name, value in require.items()}
        self._lock = threading.Lock()

    def made(self, method: str) -> list[Request]:
        return [request for request in self.requests if request.method == method]

    def _rule(self, request: Request) -> Rule | None:
        with self._lock:
            self.requests.append(request)
            for rule in self.rules:
                if (
                    rule.times > 0
                    and rule.method == request.method
                    and request.path.endswith(rule.suffix)
                ):
                    rule.times -= 1
                    return rule
        return None

    def handle(self, handler: BaseHTTPRequestHandler) -> None:
        length = int(handler.headers.get("content-length", "0"))
        body = handler.rfile.read(length)
        headers = {name.lower(): value for name, value in handler.headers.items()}
        request = Request(handler.command, handler.path, headers)
        rule = self._rule(request)
        if any(headers.get(name) != value for name, value in self._require.items()):
            # A careless perimeter, which repeats what it was sent.
            refusal = {"title": "Unauthorized", "detail": f"sent {request.credentials}"}
            _respond(handler, 401, json.dumps(refusal).encode(), {})
            return
        if rule is not None and rule.status is not None:
            answer = rule.body
            content = (
                answer if isinstance(answer, bytes) else json.dumps(answer).encode()
            )
            _respond(handler, rule.status, content, rule.headers)
            return
        forwarded = httpx.request(
            handler.command,
            self._upstream + handler.path,
            content=body,
            headers={"content-type": headers.get("content-type", "")},
            trust_env=False,
            # Patient, as the target's first answer on a cold CI runner can take
            # longer than HTTPX's 5 s, and a lost answer fails a test.
            timeout=60,
        )
        if rule is not None and rule.delay:
            time.sleep(rule.delay)
        if rule is not None and rule.lose:
            handler.close_connection = True
            return
        _respond(
            handler,
            forwarded.status_code,
            forwarded.content,
            {"content-type": forwarded.headers["content-type"]},
            drip=rule.drip if rule is not None else 0.0,
        )


def _respond(
    handler: BaseHTTPRequestHandler,
    status: int,
    content: bytes,
    headers: Mapping[str, str],
    drip: float = 0.0,
) -> None:
    try:
        handler.send_response(status)
        for name, value in headers.items():
            handler.send_header(name, value)
        handler.send_header("content-length", str(len(content)))
        handler.end_headers()
        if not drip:
            handler.wfile.write(content)
        for byte in content if drip else b"":
            time.sleep(drip)
            handler.wfile.write(bytes([byte]))
            handler.wfile.flush()
    except OSError:
        # The client stopped waiting.
        handler.close_connection = True


@contextmanager
def perimeter(
    upstream: str,
    require: Mapping[str, str] | None = None,
    tls: ssl.SSLContext | None = None,
) -> Generator[Perimeter]:
    stand_in = Perimeter(upstream, require or {})

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            stand_in.handle(self)

        def do_POST(self) -> None:
            stand_in.handle(self)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    if tls is not None:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        server.handle_error = lambda request, client_address: None
    scheme = "http" if tls is None else "https"
    stand_in.url = f"{scheme}://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield stand_in
    finally:
        server.shutdown()
        server.server_close()


def authority_in(folder: Path) -> tuple[Path, ssl.SSLContext]:
    """A certificate authority of the test's own, and a server's context with a
    certificate it signed for the loopback address."""
    now = datetime.datetime.now(datetime.UTC)
    day = datetime.timedelta(days=1)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test authority")])
    certificates: list[x509.Certificate] = []
    for subject, public_key, is_ca in (
        (name, ca_key.public_key(), True),
        (x509.Name([]), key.public_key(), False),
    ):
        builder = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(name)
            .public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - day)
            .not_valid_after(now + day)
            .add_extension(x509.BasicConstraints(is_ca, None), critical=True)
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                critical=False,
            )
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=is_ca,
                    crl_sign=is_ca,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
        )
        if not is_ca:
            address = x509.IPAddress(ipaddress.ip_address("127.0.0.1"))
            builder = builder.add_extension(
                x509.SubjectAlternativeName([address]), critical=True
            ).add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
            )
        certificates.append(builder.sign(ca_key, hashes.SHA256()))
    authority, certificate = certificates
    pem = serialization.Encoding.PEM
    (folder / "ca.pem").write_bytes(authority.public_bytes(pem))
    (folder / "server.pem").write_bytes(
        certificate.public_bytes(pem)
        + key.private_bytes(
            pem,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "server.pem")
    return folder / "ca.pem", context
