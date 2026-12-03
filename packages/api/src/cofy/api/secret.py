"""Secrets: credentials, such as an integration's API key, given as their value or encrypted.

Only written to disk does a secret hold what it was given. Anywhere else, such as an API response, it says nothing but
the id of what it stores, which only keeps it there: `storing_secrets`."""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated, Any, Self

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    PrivateAttr,
    SecretStr,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    ValidationInfo,
    model_serializer,
    model_validator,
)

NAME_PATTERN = r"^[a-zA-Z0-9_-]+$"
"""What a name may hold, such as an API token's."""

DECRYPTION_KEY = "decryption_key"
"""The validation context entry holding the private key that encrypted secrets are decrypted with."""

_SUITE = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
_INFO = b"cofy secret"


def generate_keypair() -> tuple[str, str]:
    """A new private key to decrypt secrets with, and the public key to encrypt them with, both base64."""
    private_key = X25519PrivateKey.generate()
    return (
        base64.b64encode(private_key.private_bytes_raw()).decode(),
        base64.b64encode(private_key.public_key().public_bytes_raw()).decode(),
    )


def encrypt_secret(value: str, public_key: str) -> str:
    """*value* encrypted with *public_key*, as base64, for a secret's `encrypted`."""
    key = X25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
    return base64.b64encode(_SUITE.encrypt(value.encode(), key, info=_INFO)).decode()


def decrypt_secret(encrypted: str, private_key: str) -> str:
    """The value *encrypted* was made from, with the private key of the public key it was encrypted with."""
    key = X25519PrivateKey.from_private_bytes(base64.b64decode(private_key, validate=True))
    return _SUITE.decrypt(base64.b64decode(encrypted, validate=True), key, info=_INFO).decode()


def _dump_value(value: SecretStr, info: SerializationInfo) -> str:
    # `round_trip=True` marks the serialization that is written to disk, the only place the value belongs.
    return value.get_secret_value() if info.round_trip else str(value)


SecretValue = Annotated[SecretStr, PlainSerializer(_dump_value, return_type=str, when_used="always")]
"""A secret's value itself, such as an API token's, only revealed when its configuration is written to disk."""


def secret_id(encrypted: str) -> str:
    """The id of a secret stored as *encrypted*: what reports it, without giving anything of it away."""
    return hashlib.sha256(encrypted.encode()).hexdigest()


@dataclass(frozen=True)
class _Storing:
    encryption_key: str
    stored: dict[str, str]


_storing: ContextVar[_Storing | None] = ContextVar("storing_secrets", default=None)


@contextmanager
def storing_secrets(encryption_key: str, stored: Iterable[Secret] = ()) -> Generator[None]:
    """While the block validates secrets to store: encrypt each value given with *encryption_key*, and take the id of
    each of the *stored* secrets for that secret."""
    token = _storing.set(
        _Storing(
            encryption_key, {secret_id(secret.encrypted): secret.encrypted for secret in stored if secret.encrypted}
        )
    )
    try:
        yield
    finally:
        _storing.reset(token)


class Secret(BaseModel):
    """A credential, given as its value or encrypted with `encrypt_secret`.

    Where secrets are stored - by the management API - the id of a stored one keeps it; a value given beside it replaces
    it.
    """

    # Marked for forms to offer a write-only input.
    model_config = ConfigDict(json_schema_extra={"x-secret": True})

    value: SecretValue | None = Field(None, description="The secret itself.")
    encrypted: str | None = Field(None, description="The secret, encrypted with `encrypt_secret`.")
    stored: str | None = Field(None, description="The id of the stored secret to keep, as it was reported.")

    # From the validation context, so the key never becomes part of the settings.
    _decryption_key: str | None = PrivateAttr(default=None)

    @model_validator(mode="before")
    @classmethod
    def _store(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        storing = _storing.get()
        data = dict(data)
        stored = data.pop("stored", None)
        if (value := data.get("value")) is not None:
            if storing is None:
                return data
            plain = value.get_secret_value() if isinstance(value, SecretStr) else value
            return {"encrypted": encrypt_secret(plain, storing.encryption_key)}
        if stored is None:
            return data
        if storing is None or stored not in storing.stored:
            raise ValueError("A secret's id is of no secret stored here")
        return {**data, "encrypted": storing.stored[stored]}

    @model_validator(mode="after")
    def _check_value_or_encrypted(self, info: ValidationInfo) -> Self:
        if (self.value is None) == (self.encrypted is None):
            raise ValueError("A secret takes either a value or an encrypted value")
        self._decryption_key = (info.context or {}).get(DECRYPTION_KEY)
        return self

    # Unannotated, so its schema stays the model's own.
    @model_serializer(mode="wrap")
    def _dump(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo):
        if info.round_trip:
            # Only an input: once validated, it is the secret it stands for.
            return {key: value for key, value in handler(self).items() if key != "stored"}
        return {"stored": secret_id(self.encrypted)} if self.encrypted is not None else {}

    def reveal(self) -> str:
        """The secret's actual value."""
        if self.value is not None:
            return self.value.get_secret_value()
        assert self.encrypted is not None
        if self._decryption_key is None:
            raise ValueError("A secret is encrypted, but no key was given to decrypt it with")
        try:
            return decrypt_secret(self.encrypted, self._decryption_key)
        # Raised without its cause, which could only point at the key or the ciphertext.
        except (InvalidTag, ValueError):
            raise ValueError("A secret cannot be decrypted with the given key") from None
