"""The two GitHub REST calls the Reporter needs. The token only travels in the header."""

from collections.abc import Sequence
from dataclasses import dataclass

import httpx

from reconagent.errors import ReporterError

API_URL = "https://api.github.com"
LABEL = "reconagent-demo"
TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class IssueRef:
    number: int
    url: str


class GitHubIssues:
    def __init__(
        self, *, repo: str, token: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._repo = repo
        self._token = token
        self._transport = transport

    def create_issue(self, title: str, body: str, labels: Sequence[str]) -> IssueRef:
        payload = {"title": title, "body": body, "labels": list(labels)}
        data = self._request("POST", f"/repos/{self._repo}/issues", json=payload)
        return _ref(data)

    def find_by_marker(self, marker: str) -> IssueRef | None:
        """The issue of this repository whose body holds the marker, if any."""
        query = f'repo:{self._repo} is:issue label:{LABEL} in:body "{marker}"'
        data = self._request("GET", "/search/issues", params={"q": query})
        # Search is fuzzy, so confirm both. Only collaborators can set the label, which
        # keeps an issue opened by a stranger from being adopted as the ticket.
        for item in data.get("items", []):
            labels = {label.get("name") for label in item.get("labels") or []}
            if LABEL in labels and marker in (item.get("body") or ""):
                return _ref(item)
        return None

    def _request(self, method: str, path: str, **kwargs) -> dict:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "reconagent",
        }
        try:
            with httpx.Client(
                base_url=API_URL, timeout=TIMEOUT_SECONDS, transport=self._transport
            ) as client:
                response = client.request(method, path, headers=headers, **kwargs)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as error:
            raise ReporterError(
                f"GitHub refused the request (HTTP {error.response.status_code})"
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            raise ReporterError(f"GitHub could not be reached ({type(error).__name__})") from error


def _ref(data: dict) -> IssueRef:
    try:
        return IssueRef(number=int(data["number"]), url=str(data["html_url"]))
    except (KeyError, TypeError, ValueError) as error:
        raise ReporterError("GitHub returned an unexpected answer") from error
