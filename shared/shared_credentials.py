"""
Shared credential storage for all production tools.

This module provides centralized credential management that all tools can use.
Credentials are stored once and shared across all applications.
"""
import keyring
from typing import Optional, Tuple

# Shared service name for all production tools
SHARED_SSH_SERVICE = "production_tools_shared_ssh"
SHARED_EMAIL_SERVICE = "production_tools_shared_email"


def get_shared_ssh_credentials() -> Optional[Tuple[str, str, str]]:
    """
    Return shared SSH (host, username, password) from keyring if present.

    Returns:
        Tuple of (host, username, password) or None if not stored
    """
    host_key = f"{SHARED_SSH_SERVICE}_host"
    stored_host = keyring.get_password(SHARED_SSH_SERVICE, host_key)
    if not stored_host:
        return None

    username_key = f"{SHARED_SSH_SERVICE}_username"
    stored_username = keyring.get_password(SHARED_SSH_SERVICE, username_key)
    if not stored_username:
        return None

    password = keyring.get_password(SHARED_SSH_SERVICE, f"{stored_host}_{stored_username}")
    if not password:
        return None

    return stored_host, stored_username, password


def save_shared_ssh_credentials(host: str, username: str, password: str) -> None:
    """Save SSH credentials to shared keyring storage."""
    host_key = f"{SHARED_SSH_SERVICE}_host"
    username_key = f"{SHARED_SSH_SERVICE}_username"
    keyring.set_password(SHARED_SSH_SERVICE, host_key, host)
    keyring.set_password(SHARED_SSH_SERVICE, username_key, username)
    keyring.set_password(SHARED_SSH_SERVICE, f"{host}_{username}", password)


def clear_shared_ssh_credentials() -> None:
    """Remove shared SSH credentials from keyring."""
    host_key = f"{SHARED_SSH_SERVICE}_host"
    username_key = f"{SHARED_SSH_SERVICE}_username"

    stored_host = keyring.get_password(SHARED_SSH_SERVICE, host_key)
    stored_username = keyring.get_password(SHARED_SSH_SERVICE, username_key)

    if stored_host and stored_username:
        try:
            keyring.delete_password(SHARED_SSH_SERVICE, f"{stored_host}_{stored_username}")
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_username:
        try:
            keyring.delete_password(SHARED_SSH_SERVICE, username_key)
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_host:
        try:
            keyring.delete_password(SHARED_SSH_SERVICE, host_key)
        except keyring.errors.PasswordDeleteError:
            pass


def get_shared_email_credentials() -> Optional[Tuple[str, str, str]]:
    """Return shared email (server, username, password) from keyring if present."""
    server_key = f"{SHARED_EMAIL_SERVICE}_server"
    stored_server = keyring.get_password(SHARED_EMAIL_SERVICE, server_key)
    if not stored_server:
        return None

    username_key = f"{SHARED_EMAIL_SERVICE}_username"
    stored_username = keyring.get_password(SHARED_EMAIL_SERVICE, username_key)
    if not stored_username:
        return None

    password = keyring.get_password(SHARED_EMAIL_SERVICE, f"{stored_server}_{stored_username}")
    if not password:
        return None

    return stored_server, stored_username, password


def save_shared_email_credentials(server: str, username: str, password: str) -> None:
    """Save email credentials to shared keyring storage."""
    server_key = f"{SHARED_EMAIL_SERVICE}_server"
    username_key = f"{SHARED_EMAIL_SERVICE}_username"
    keyring.set_password(SHARED_EMAIL_SERVICE, server_key, server)
    keyring.set_password(SHARED_EMAIL_SERVICE, username_key, username)
    keyring.set_password(SHARED_EMAIL_SERVICE, f"{server}_{username}", password)


def clear_shared_email_credentials() -> None:
    """Remove shared email credentials from keyring."""
    server_key = f"{SHARED_EMAIL_SERVICE}_server"
    username_key = f"{SHARED_EMAIL_SERVICE}_username"

    stored_server = keyring.get_password(SHARED_EMAIL_SERVICE, server_key)
    stored_username = keyring.get_password(SHARED_EMAIL_SERVICE, username_key)

    if stored_server and stored_username:
        try:
            keyring.delete_password(SHARED_EMAIL_SERVICE, f"{stored_server}_{stored_username}")
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_username:
        try:
            keyring.delete_password(SHARED_EMAIL_SERVICE, username_key)
        except keyring.errors.PasswordDeleteError:
            pass

    if stored_server:
        try:
            keyring.delete_password(SHARED_EMAIL_SERVICE, server_key)
        except keyring.errors.PasswordDeleteError:
            pass


def has_shared_credentials() -> bool:
    """Check if shared SSH credentials are stored."""
    return get_shared_ssh_credentials() is not None


def has_shared_email_credentials() -> bool:
    """Check if shared email credentials are stored."""
    return get_shared_email_credentials() is not None
