"""Logins.

* At start-up the user chooses the casino and logs in with that casino's account:
  Limassol → ``tglim``, Nicosia → ``tgnic``. The casino decides which pits are shown
  (``domain/pits.py``: Limassol every pit except PIT 6, Nicosia only PIT 6).
* ``admin`` unlocks every page besides the break list (and may also log in at start-up).

Only salted PBKDF2 hashes of the passwords are kept in the code. This keeps casual users away
from pages they should not change; it is not protection against someone with access to the files.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from breaklist.db.models import SITE_LIMASSOL, SITE_NICOSIA

ADMIN_USER = "admin"
ROLE_ADMIN = "admin"
ROLE_USER = "user"
_ROUNDS = 200_000

# user → (salt, hash)
_ACCOUNTS = {
    ADMIN_USER: (
        "9f4d1f3cf1229bf22822bd2f3bfa20f6",
        "7f2d6c518cea4b81e025aa3cec50ad59a1ff6f925209164f4be056762aba6584",
    ),
    "tglim": (
        "c5b6426e98d2a373eb1f7b7e140d1abd",
        "74e2bb8b44feaa3e7709f6537ae1fe3fd6ff4c2f3713d3154c33f7743aa7d238",
    ),
    "tgnic": (
        "a1eb4ec04edf55401b76d87913762557",
        "8eefc351cab987f63495a6bb09e3dd2c9f5da493374533d0ed7192c181d45ed9",
    ),
}
# The casino account of each site.
SITE_USERS = {SITE_LIMASSOL: "tglim", SITE_NICOSIA: "tgnic"}


@dataclass(frozen=True, slots=True)
class LoggedIn:
    user: str
    site: str
    role: str  # ROLE_USER or ROLE_ADMIN

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


def _password_ok(user: str, password: str) -> bool:
    salt, expected = _ACCOUNTS[user]
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _ROUNDS)
    return hmac.compare_digest(digest, bytes.fromhex(expected))


class AuthService:
    def check(self, username: str, password: str) -> bool:
        """The admin login (unlocks the admin pages)."""
        return username.strip().lower() == ADMIN_USER and _password_ok(ADMIN_USER, password)

    def login(self, site: str, username: str, password: str) -> LoggedIn | None:
        """Start-up login: the casino's own account, or admin. ``None`` when wrong."""
        user = username.strip().lower()
        if user == ADMIN_USER:
            return LoggedIn(user, site, ROLE_ADMIN) if _password_ok(user, password) else None
        if SITE_USERS.get(site) != user:  # e.g. tgnic while Limassol is chosen
            return None
        return LoggedIn(user, site, ROLE_USER) if _password_ok(user, password) else None
