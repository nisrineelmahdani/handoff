"""Loopback FastAPI service for authenticated GitHub requests."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .github.routes import router
from .pipeline.views import router as pipeline_router
from .issues import issue_link

app = FastAPI(title="Handoff", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(pipeline_router)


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
