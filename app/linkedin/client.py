"""Minimal client for the official LinkedIn API.

Scopes used: ``openid profile`` (to learn the member URN) and ``w_member_social``
(to create posts as that member). Profile edits, comments on other people's posts
and messaging are not open to individual developers, so the hub hands those to
the owner as copy-ready text instead of automating them.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO_URL = "https://api.linkedin.com/v2/userinfo"
POSTS_URL = "https://api.linkedin.com/rest/posts"
SCOPES = "openid profile w_member_social"

# Characters with meaning in LinkedIn's "little text" format; they must be escaped.
_RESERVED = re.compile(r"([\\|{}@\[\]()<>#*_~])")
_HASHTAG = re.compile(r"(?<![\w#])#(\w+)")


class LinkedInError(RuntimeError):
    pass


@dataclass
class Token:
    access_token: str
    expires_at: datetime


def to_little_text(text: str) -> str:
    """Escape reserved characters and turn ``#tag`` into LinkedIn hashtag templates."""
    parts: list[str] = []
    last = 0
    for match in _HASHTAG.finditer(text):
        parts.append(_RESERVED.sub(r"\\\1", text[last : match.start()]))
        parts.append("{hashtag|\\#|" + _RESERVED.sub(r"\\\1", match.group(1)) + "}")
        last = match.end()
    parts.append(_RESERVED.sub(r"\\\1", text[last:]))
    return "".join(parts)


def new_state() -> str:
    return secrets.token_urlsafe(24)


class LinkedInClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        api_version: str,
        http: httpx.Client | None = None,
    ) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self.api_version = api_version
        self.http = http or httpx.Client(timeout=20)

    def authorization_url(self, state: str) -> str:
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "state": state,
                "scope": SCOPES,
            }
        )
        return f"{AUTH_URL}?{query}"

    def exchange_code(self, code: str) -> Token:
        resp = self.http.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
            },
        )
        self._raise_for_status(resp, "token exchange")
        body = resp.json()
        expires = datetime.now(UTC) + timedelta(seconds=int(body.get("expires_in", 0)))
        return Token(access_token=body["access_token"], expires_at=expires)

    def person_urn(self, access_token: str) -> str:
        resp = self.http.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
        self._raise_for_status(resp, "userinfo")
        return f"urn:li:person:{resp.json()['sub']}"

    def create_post(self, access_token: str, author_urn: str, text: str) -> str:
        """Publish a public text post and return its URN."""
        resp = self.http.post(
            POSTS_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "LinkedIn-Version": self.api_version,
                "X-Restli-Protocol-Version": "2.0.0",
            },
            json={
                "author": author_urn,
                "commentary": to_little_text(text),
                "visibility": "PUBLIC",
                "distribution": {
                    "feedDistribution": "MAIN_FEED",
                    "targetEntities": [],
                    "thirdPartyDistributionChannels": [],
                },
                "lifecycleState": "PUBLISHED",
                "isReshareDisabledByAuthor": False,
            },
        )
        self._raise_for_status(resp, "create post")
        return resp.headers.get("x-restli-id", "")

    @staticmethod
    def _raise_for_status(resp: httpx.Response, what: str) -> None:
        if resp.is_success:
            return
        raise LinkedInError(f"LinkedIn {what} failed ({resp.status_code}): {resp.text[:300]}")
