import keyring
from typing import Optional, Tuple
from pathlib import Path
import sys

from config import SERVICE_NAME

SSH_SERVICE_NAME = "combined_call_widget_ssh"


def _bootstrap_shared() -> bool:
    here = Path(__file__).resolve().parent
    for cand in [here, *here.parents]:
        shared = cand / "shared"
        if (shared / "shared_credentials.py").exists():
            root_s = str(cand)
            shared_s = str(shared)
            if root_s not in sys.path:
                sys.path.insert(0, root_s)
            if shared_s not in sys.path:
                sys.path.insert(0, shared_s)
            return True
    return False


SHARED_AVAILABLE = False
if _bootstrap_shared():
    try:
        import shared_credentials
        SHARED_AVAILABLE = True
    except ImportError:
        pass


def get_stored_credentials() -> Optional[Tuple[str, str]]:
    """Return (username, password) from keyring if present, else None."""
    username_key = f"{SERVICE_NAME}_username"
    stored_username = keyring.get_password(SERVICE_NAME, username_key)
    if not stored_username:
        return None
    password = keyring.get_password(SERVICE_NAME, stored_username)
    if not password:
        return None
    return stored_username, password


def save_credentials(username: str, password: str) -> None:
    """Save username and password to keyring."""
    username_key = f"{SERVICE_NAME}_username"
    keyring.set_password(SERVICE_NAME, username_key, username)
    keyring.set_password(SERVICE_NAME, username, password)


def clear_credentials() -> None:
    """Remove stored credentials from keyring."""
    username_key = f"{SERVICE_NAME}_username"
    stored_username = keyring.get_password(SERVICE_NAME, username_key)
    if stored_username:
        try:
            keyring.delete_password(SERVICE_NAME, stored_username)
        except keyring.errors.PasswordDeleteError:
            pass
        try:
            keyring.delete_password(SERVICE_NAME, username_key)
        except keyring.errors.PasswordDeleteError:
            pass


def get_ssh_credentials() -> Optional[Tuple[str, str]]:
    """Return SSH (username, password). Shared store first, then tool-specific."""
    if SHARED_AVAILABLE:
        shared = shared_credentials.get_shared_ssh_credentials()
        if shared:
            _host, username, password = shared
            return username, password

    username_key = f"{SSH_SERVICE_NAME}_username"
    stored_username = keyring.get_password(SSH_SERVICE_NAME, username_key)
    if not stored_username:
        return None
    password = keyring.get_password(SSH_SERVICE_NAME, stored_username)
    if not password:
        return None
    return stored_username, password


def save_ssh_credentials(username: str, password: str, host: Optional[str] = None) -> None:
    """Save SSH credentials to shared store (and tool-specific fallback)."""
    from config import SSH_HOSTNAME

    ssh_host = host or SSH_HOSTNAME
    if SHARED_AVAILABLE:
        shared_credentials.save_shared_ssh_credentials(ssh_host, username, password)

    username_key = f"{SSH_SERVICE_NAME}_username"
    keyring.set_password(SSH_SERVICE_NAME, username_key, username)
    keyring.set_password(SSH_SERVICE_NAME, username, password)


def clear_ssh_credentials() -> None:
    """Remove SSH credentials from shared and tool-specific stores."""
    if SHARED_AVAILABLE:
        shared_credentials.clear_shared_ssh_credentials()

    username_key = f"{SSH_SERVICE_NAME}_username"
    stored_username = keyring.get_password(SSH_SERVICE_NAME, username_key)
    if stored_username:
        try:
            keyring.delete_password(SSH_SERVICE_NAME, stored_username)
        except keyring.errors.PasswordDeleteError:
            pass
    try:
        keyring.delete_password(SSH_SERVICE_NAME, username_key)
    except keyring.errors.PasswordDeleteError:
        pass
