"""Small security primitives: TOTP (RFC 6238), sealing secrets at rest, token formats.

TOTP is implemented here (about 30 lines) instead of adding a dependency. Secrets that must be readable later
(the TOTP seed) are sealed with AES-256-GCM under a key derived from the installation's signing secret.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..security import provisioned_secrets

STEP = 30
DIGITS = 6


def _key():
    secret = provisioned_secrets()['signing_secret'].encode()
    return hashlib.sha256(b'pact-platform-seal-v1:' + secret).digest()


def seal(plaintext: str) -> str:
    nonce = os.urandom(12)
    sealed = AESGCM(_key()).encrypt(nonce, plaintext.encode(), b'pact')
    return 'v1:' + base64.urlsafe_b64encode(nonce + sealed).decode()


def unseal(value: str) -> str:
    if not value.startswith('v1:'):
        raise ValueError('Unknown sealed format.')
    raw = base64.urlsafe_b64decode(value[3:].encode())
    return AESGCM(_key()).decrypt(raw[:12], raw[12:], b'pact').decode()


def new_totp_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip('=')


def _b32(secret):
    return base64.b32decode(secret + '=' * (-len(secret) % 8), casefold=True)


def totp(secret: str, counter: int) -> str:
    digest = hmac.new(_b32(secret), struct.pack('>Q', counter), 'sha1').digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return str(code).zfill(DIGITS)


def totp_now(secret: str, at: float | None = None) -> str:
    return totp(secret, int((at or time.time()) // STEP))


def totp_verify(secret: str, code: str, last_counter: int = 0, at: float | None = None, window: int = 1):
    """Return the matching time-step counter, or None. Rejects counters already used (replay)."""
    code = (code or '').strip().replace(' ', '')
    if not code.isdigit() or len(code) != DIGITS:
        return None
    now = int((at or time.time()) // STEP)
    for counter in range(now - window, now + window + 1):
        if counter > last_counter and hmac.compare_digest(totp(secret, counter), code):
            return counter
    return None


def otpauth_uri(secret: str, username: str, issuer: str = 'PACT-Compute') -> str:
    from urllib.parse import quote
    return f'otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}'


def recovery_codes(count=8):
    codes = ['-'.join(secrets.token_hex(2) for _ in range(3)) for _ in range(count)]
    return codes, [hashlib.sha256(c.encode()).hexdigest() for c in codes]


def new_api_token():
    """Tokens look like pact_<8 char prefix>_<secret>. Only the SHA-256 digest is stored; the prefix is shown."""
    prefix = secrets.token_hex(4)
    raw = f'pact_{prefix}_{secrets.token_urlsafe(30)}'
    return raw, prefix, hashlib.sha256(raw.encode()).hexdigest()


def ssh_fingerprint(public_key: str) -> str:
    parts = public_key.strip().split()
    if len(parts) < 2 or not parts[0].startswith(('ssh-', 'ecdsa-', 'sk-')):
        raise ValueError('Paste an OpenSSH public key such as "ssh-ed25519 AAAA... user@host".')
    try:
        blob = base64.b64decode(parts[1].encode(), validate=True)
    except ValueError as error:
        raise ValueError('The key body is not valid base64.') from error
    return 'SHA256:' + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('=')
