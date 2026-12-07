"""Zepp account credentials and session kept in the OS credential store (Windows Credential Manager)."""

import keyring

SERVICE = "zepp-dashboard"
# keyring stores passwords per (service, username); this fixed slot remembers which email is in use.
EMAIL_SLOT = "account-email"
APP_TOKEN_SLOT = "app-token"
USER_ID_SLOT = "user-id"


class MissingCredentialsError(Exception):
    def __init__(self) -> None:
        super().__init__("No Zepp credentials stored. Run `zepp-dashboard login` first.")


def save(email: str, password: str) -> None:
    keyring.set_password(SERVICE, EMAIL_SLOT, email)
    keyring.set_password(SERVICE, email, password)


def load() -> tuple[str, str]:
    email = keyring.get_password(SERVICE, EMAIL_SLOT)
    password = keyring.get_password(SERVICE, email) if email else None
    if not email or not password:
        raise MissingCredentialsError()
    return email, password


def save_session(app_token: str, user_id: str) -> None:
    keyring.set_password(SERVICE, APP_TOKEN_SLOT, app_token)
    keyring.set_password(SERVICE, USER_ID_SLOT, user_id)


def load_session() -> tuple[str, str] | None:
    """The stored app token and user id, or None before the first login."""
    app_token = keyring.get_password(SERVICE, APP_TOKEN_SLOT)
    user_id = keyring.get_password(SERVICE, USER_ID_SLOT)
    if not app_token or not user_id:
        return None
    return app_token, user_id
