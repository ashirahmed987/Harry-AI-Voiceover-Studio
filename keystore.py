"""The Gemini API key, kept in the system keyring (GNOME Keyring / libsecret).

The key is never written to config.json, logs or the repo. Only its last
4 characters and the date it was added are shown in Settings.
"""
import gi

gi.require_version("Secret", "1")
from gi.repository import GLib, Secret  # noqa: E402

SCHEMA = Secret.Schema.new(
    "io.local.harry.ApiKey", Secret.SchemaFlags.NONE,
    {"app": Secret.SchemaAttributeType.STRING, "kind": Secret.SchemaAttributeType.STRING})
ATTRS = {"app": "harry", "kind": "gemini-api-key"}


class KeyStoreError(Exception):
    pass


def load() -> str:
    try:
        return Secret.password_lookup_sync(SCHEMA, ATTRS, None) or ""
    except GLib.Error as e:
        raise KeyStoreError(e.message) from None


def save(key: str) -> None:
    try:
        ok = Secret.password_store_sync(SCHEMA, ATTRS, Secret.COLLECTION_DEFAULT,
                                        "Harry — Gemini API key", key, None)
    except GLib.Error as e:
        raise KeyStoreError(e.message) from None
    if not ok:
        raise KeyStoreError("The keyring didn't save the key")


def remove() -> None:
    try:
        Secret.password_clear_sync(SCHEMA, ATTRS, None)
    except GLib.Error as e:
        raise KeyStoreError(e.message) from None
