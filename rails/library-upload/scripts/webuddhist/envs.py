"""The environments of the library, each with its own data and its own API key.

  dev      https://dev.library.webuddhist.com/api
  testing  https://testing.library.webuddhist.com/api
  prod     https://library.webuddhist.com/api           (protected)

A vault can add others in 4-SYSTEM/library-upload.json under "environments". A `protected` one needs
`--confirm <name>` on top of `--yes` for any change.

The key is `<name>_api_key`, such as `dev_api_key=…`, in the git-ignored `.env` at the vault root or in
4-SYSTEM/scripts/, or `<NAME>_API_KEY` in the shell. It is only sent to its own environment, and never printed.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .vault import CONFIG, VAULT


@dataclass(frozen=True)
class Env:
    name: str
    url: str
    protected: bool = False

    @property
    def key_name(self) -> str:
        return f"{self.name}_api_key"

    def api_key(self) -> str | None:
        if key := os.environ.get(self.key_name.upper()):
            return key
        for file in (VAULT / ".env", VAULT / "4-SYSTEM/scripts/.env"):
            for line in file.read_text(encoding="utf-8").splitlines() if file.is_file() else ():
                name, _, value = line.strip().removeprefix("export ").partition("=")
                if name.strip().lower() == self.key_name and value.strip():
                    return value.strip().strip("\"'")
        return None

    def headers(self) -> dict:
        """Categories and tags belong to an application. Ours is "webuddhist"."""
        return {"X-API-Key": self.api_key() or "", "X-Application": "webuddhist"}


ENVIRONMENTS = {
    "dev": Env("dev", "https://dev.library.webuddhist.com/api"),
    "testing": Env("testing", "https://testing.library.webuddhist.com/api"),
    "prod": Env("prod", "https://library.webuddhist.com/api", protected=True),
} | {
    name: Env(name, settings["url"], settings.get("protected", False))
    for name, settings in CONFIG.get("environments", {}).items()
}


def get(name: str) -> Env:
    """The environment, when there is a key for it."""
    env = ENVIRONMENTS[name]
    if not env.api_key():
        raise SystemExit(f"{name} needs its own API key: add {env.key_name}=… to the git-ignored .env "
                         "(vault root or 4-SYSTEM/scripts/). Never paste it into chat.")
    return env


def check_confirmed(env: Env, confirmed: str | None):
    """Stop, unless the person who changes a protected environment has named it."""
    if env.protected and confirmed != env.name:
        raise SystemExit(f"{env.name} is protected: add --confirm {env.name}")
