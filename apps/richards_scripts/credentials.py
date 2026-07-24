"""Secure credential storage using system keyring."""
import keyring
from typing import Optional, Tuple
import sys
from pathlib import Path

SSH_SERVICE_NAME = "richards_scripts_ssh"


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


def get_ssh_credentials() -> Optional[Tuple[str, str, str]]:
    """Return SSH (host, username, password). Shared first, then tool-specific."""
    if SHARED_AVAILABLE:
        shared_creds = shared_credentials.get_shared_ssh_credentials()
        if shared_creds:
            return shared_creds

    host_key = f"{SSH_SERVICE_NAME}_host"
    stored_host = keyring.get_password(SSH_SERVICE_NAME, host_key)
    if not stored_host:
        return None

    username_key = f"{SSH_SERVICE_NAME}_username"
    stored_username = keyring.get_password(SSH_SERVICE_NAME, username_key)
    if not stored_username:
        return None

    password = keyring.get_password(SSH_SERVICE_NAME, f"{stored_host}_{stored_username}")
    if not password:
        return None

    return stored_host, stored_username, password


def save_ssh_credentials(host: str, username: str, password: str, use_shared: bool = False) -> None:
    """Save SSH host, username and password to keyring."""
    if use_shared and SHARED_AVAILABLE:
        shared_credentials.save_shared_ssh_credentials(host, username, password)
    else:
        host_key = f"{SSH_SERVICE_NAME}_host"
        username_key = f"{SSH_SERVICE_NAME}_username"
        keyring.set_password(SSH_SERVICE_NAME, host_key, host)
        keyring.set_password(SSH_SERVICE_NAME, username_key, username)
        keyring.set_password(SSH_SERVICE_NAME, f"{host}_{username}", password)


def clear_ssh_credentials() -> None:
    """Remove SSH credentials from keyring."""
    host_key = f"{SSH_SERVICE_NAME}_host"
    username_key = f"{SSH_SERVICE_NAME}_username"

    stored_host = keyring.get_password(SSH_SERVICE_NAME, host_key)
    stored_username = keyring.get_password(SSH_SERVICE_NAME, username_key)

    if stored_host and stored_username:
        try:
            keyring.delete_password(SSH_SERVICE_NAME, f"{stored_host}_{stored_username}")
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_username:
        try:
            keyring.delete_password(SSH_SERVICE_NAME, username_key)
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_host:
        try:
            keyring.delete_password(SSH_SERVICE_NAME, host_key)
        except keyring.errors.PasswordDeleteError:
            pass
