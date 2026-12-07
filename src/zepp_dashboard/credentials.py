"""Zepp account credentials kept in the OS credential store (Windows Credential Manager)."""

import keyring

SERVICE = "zepp-dashboard"
# keyring stores passwords per (service, username); this fixed slot remembers which email is in use.
EMAIL_SLOT = "account-email"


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
