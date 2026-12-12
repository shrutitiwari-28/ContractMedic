import json
import logging
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException


logger = logging.getLogger("contractmedic.github")

GITHUB_API = "https://api.github.com"
GITHUB_URL_PATTERN = re.compile(
    r"^https?://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+)/?$"
)


def connect_github_repository(repository_url: str) -> dict:
    match = GITHUB_URL_PATTERN.fullmatch(repository_url.strip())

    if not match:
        raise HTTPException(
            status_code=400,
            detail="Provide a valid public GitHub repository URL.",
        )

    owner, repository = match.groups()
    repository = repository.removesuffix(".git")

    if not repository:
        raise HTTPException(
            status_code=400,
            detail="GitHub repository name is missing.",
        )

    api_url = f"{GITHUB_API}/repos/{owner}/{repository}"

    request = Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "ContractMedic",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    try:
        with urlopen(request, timeout=10) as response:
            metadata = json.loads(response.read().decode("utf-8"))

    except HTTPError as error:
        if error.code == 404:
            raise HTTPException(
                status_code=404,
                detail="GitHub repository not found or not publicly accessible.",
            )

        if error.code == 403 or error.code == 429:
            raise HTTPException(
                status_code=503,
                detail="GitHub API rate limit reached. Try again later.",
            )

        logger.warning("GitHub API returned HTTP %s", error.code)
        raise HTTPException(
            status_code=502,
            detail="GitHub could not process the repository request.",
        )

    except (URLError, TimeoutError, OSError):
        logger.warning("GitHub API connection failed.")
        raise HTTPException(
            status_code=503,
            detail="Could not connect to GitHub. Try again later.",
        )

    except (json.JSONDecodeError, UnicodeDecodeError):
        logger.error("GitHub API returned an invalid response.")
        raise HTTPException(
            status_code=502,
            detail="GitHub returned an invalid repository response.",
        )

    return {
        "provider": "github",
        "repository": metadata["name"],
        "full_name": metadata["full_name"],
        "owner": metadata["owner"]["login"],
        "description": metadata.get("description"),
        "default_branch": metadata["default_branch"],
        "private": metadata["private"],
        "html_url": metadata["html_url"],
        "clone_url": metadata["clone_url"],
        "stars": metadata["stargazers_count"],
        "language": metadata.get("language"),
        "status": "connected",
    }