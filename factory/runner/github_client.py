import httpx

import config


def verify_issue(issue_number: int) -> tuple[bool, str]:
    """Verify the issue belongs to the configured repo, was created by
    the allowed author, and currently has the required label."""
    url = f"https://api.github.com/repos/{config.GITHUB_REPO}/issues/{issue_number}"
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"

    try:
        response = httpx.get(url, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        return False, f"GitHub request failed: {exc}"

    if response.status_code != 200:
        return False, f"GitHub API returned {response.status_code}"

    data = response.json()
    author = (data.get("user") or {}).get("login")
    if author != config.ALLOWED_ISSUE_AUTHOR:
        return False, f"Issue author '{author}' is not allowed"

    labels = {label["name"] for label in data.get("labels", [])}
    if config.REQUIRED_LABEL not in labels:
        return False, f"Issue is missing required label '{config.REQUIRED_LABEL}'"

    return True, "ok"
