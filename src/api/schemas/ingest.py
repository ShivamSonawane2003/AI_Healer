"""Ingestion API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl, SecretStr


class URLIngestRequest(BaseModel):
    """Request to ingest a URL."""
    url: HttpUrl
    wait_for_selector: str | None = Field(None, description="Optional selector to wait for before capturing.")
    js_to_execute: str | None = Field(None, description="Optional JS to execute before capturing.")
    capture_screenshot: bool = False
    username: str | None = Field(None, description="Optional login username/email for authenticated crawling.")
    password: SecretStr | None = Field(None, description="Optional login password for authenticated crawling.")
    username_selector: str | None = Field(None, description="Optional selector for the username/email field.")
    password_selector: str | None = Field(None, description="Optional selector for the password field.")
    submit_selector: str | None = Field(None, description="Optional selector for the login submit control.")
    post_login_selector: str | None = Field(None, description="Optional selector to wait for after login.")
    select_role: str | None = Field(None, description="Visible text of the role to click after login (e.g. 'Super Admin').")
    select_system: str | None = Field(None, description="Visible text of the system to click after role selection (e.g. 'LearnPro').")


class RepoIngestRequest(BaseModel):
    """Request to ingest a Git repository."""
    repo_url: HttpUrl
    branch: str = "main"
    sub_path: str | None = Field(None, description="Optional sub-directory to scan.")


class IngestResponse(BaseModel):
    """Response from an ingestion request."""
    job_id: str
    message: str = "Ingestion job started"
