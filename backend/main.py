"""Internal FastAPI service. GitHub credentials and code execution stay outside HTTP."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .issues import issue_link

app = FastAPI(title="Handoff", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "ok"}


class Issue(BaseModel):
    url: str


@app.post("/internal/github/issue")
def normalize_issue(issue: Issue):
    try:
        return {"url": issue_link(issue.url)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
