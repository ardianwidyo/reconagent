"""In-memory GitHub Issues API served through `httpx.MockTransport`."""

import json

import httpx


class FakeGitHub:
    """Records created issues, supports marker search, and can be told to fail."""

    def __init__(self, repo: str = "owner/reconagent") -> None:
        self.repo = repo
        self.issues: list[dict] = []
        self.requests: list[httpx.Request] = []
        self.fail_with: int | Exception | None = None

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.fail_with, Exception):
            raise self.fail_with
        if self.fail_with is not None:
            return httpx.Response(self.fail_with, json={"message": "failure"})
        if request.method == "POST" and request.url.path == f"/repos/{self.repo}/issues":
            return self._create(json.loads(request.content))
        if request.method == "GET" and request.url.path == "/search/issues":
            return self._search(request.url.params["q"])
        return httpx.Response(404, json={"message": "Not Found"})

    def _create(self, payload: dict) -> httpx.Response:
        number = len(self.issues) + 1
        issue = {
            **payload,
            "labels": [{"name": name} for name in payload.get("labels", [])],
            "number": number,
            "html_url": f"https://github.com/{self.repo}/issues/{number}",
        }
        self.issues.append(issue)
        return httpx.Response(201, json=issue)

    def _search(self, query: str) -> httpx.Response:
        marker = query.split('"')[1] if '"' in query else query
        items = [i for i in self.issues if marker in i.get("body", "")]
        return httpx.Response(200, json={"total_count": len(items), "items": items})
