"""SQLAlchemy ORM models for AI-Healer."""

from __future__ import annotations

import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


DB_SCHEMA = "tbl_ai"


class Snapshot(Base):
    """A point-in-time snapshot of a DOM structure."""
    __tablename__ = "snapshots"
    __table_args__ = {"schema": DB_SCHEMA}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str] = mapped_column(String(1024), index=True)
    source_type: Mapped[str] = mapped_column(String(50), default="url")  # url, file, repo
    dom_hash: Mapped[str] = mapped_column(String(64), index=True, default="")
    raw_html_path: Mapped[str] = mapped_column(String(1024), default="")

    raw_html: Mapped[str] = mapped_column(Text, nullable=True, default=None)

    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )

    # Relationships
    chunks: Mapped[list["Chunk"]] = relationship(back_populates="snapshot", cascade="all, delete")
    selector_states: Mapped[list["SelectorState"]] = relationship(
        back_populates="snapshot", cascade="all, delete"
    )


class Selector(Base):
    """A tracked UI selector (e.g., a button locator)."""
    __tablename__ = "selectors"
    __table_args__ = (
        Index("ix_selector_original_selector", "original_selector"),
        {"schema": DB_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255), default="")

    # The actual selector string (CSS, XPath, etc.)
    original_selector: Mapped[str] = mapped_column(Text, default="")

    target_url_pattern: Mapped[str] = mapped_column(String(1024), nullable=True)
    selector_type: Mapped[str] = mapped_column(String(50), default="css")  # css, xpath, id
    framework: Mapped[str] = mapped_column(String(50), nullable=True, default=None)

    # Health status tracked here for quick lookups
    status: Mapped[str] = mapped_column(String(50), default="unknown")  # unknown, healthy, broken

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationships
    states: Mapped[list["SelectorState"]] = relationship(back_populates="selector", cascade="all, delete")
    patches: Mapped[list["Patch"]] = relationship(back_populates="selector")


class SelectorState(Base):
    """The state of a selector in a specific snapshot."""
    __tablename__ = "selector_states"
    __table_args__ = (
        # Composite index for the most common query: all broken states in a snapshot
        Index("ix_selector_state_snapshot_broken", "snapshot_id", "is_broken"),
        {"schema": DB_SCHEMA},
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    selector_id: Mapped[UUID] = mapped_column(ForeignKey("tbl_ai.selectors.id"), index=True)
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("tbl_ai.snapshots.id"), index=True)

    value: Mapped[str] = mapped_column(Text, default="")
    is_broken: Mapped[bool] = mapped_column(Boolean, default=False)
    stability_score: Mapped[float] = mapped_column(Float, nullable=True)
    breakage_probability: Mapped[float] = mapped_column(Float, nullable=True)
    features_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )

    # Relationships
    selector: Mapped["Selector"] = relationship(back_populates="states")
    snapshot: Mapped["Snapshot"] = relationship(back_populates="selector_states")


class Chunk(Base):
    """A semantic chunk of the DOM used for RAG."""
    __tablename__ = "chunks"
    __table_args__ = {"schema": DB_SCHEMA}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("tbl_ai.snapshots.id"), index=True)

    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    text_content: Mapped[str] = mapped_column(Text, default="")
    html_content: Mapped[str] = mapped_column(Text, default="")
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    node_type: Mapped[str] = mapped_column(String(100), nullable=True)

    # Relationships
    snapshot: Mapped["Snapshot"] = relationship(back_populates="chunks")


class Job(Base):
    """Background task tracking."""
    __tablename__ = "jobs"
    __table_args__ = {"schema": DB_SCHEMA}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    job_type: Mapped[str] = mapped_column(String(50))   # ingest_url, analyze, heal, train
    status: Mapped[str] = mapped_column(String(50), default="pending")  # pending, running, success, failed
    target_id: Mapped[str] = mapped_column(String(255), nullable=True)  # URL or snapshot/selector ID

    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow
    )


class Patch(Base):
    """A generated fix for a broken selector."""
    __tablename__ = "patches"
    __table_args__ = {"schema": DB_SCHEMA}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    selector_id: Mapped[UUID] = mapped_column(ForeignKey("tbl_ai.selectors.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("tbl_ai.jobs.id"), nullable=True)

    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    strategy: Mapped[str] = mapped_column(String(50), default="rule")  # ml, llm, rule
    confidence: Mapped[float] = mapped_column(Float, default=0.0)

    status: Mapped[str] = mapped_column(String(50), default="proposed")  # proposed, validated, rejected
    validation_diff: Mapped[str] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )

    # Relationships
    selector: Mapped["Selector"] = relationship(back_populates="patches")


class ModelRegistry(Base):
    """Trained ML models registry."""
    __tablename__ = "model_registry"
    __table_args__ = {"schema": DB_SCHEMA}

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    model_name: Mapped[str] = mapped_column(String(100))  # stability_predictor, breakage_predictor
    version: Mapped[str] = mapped_column(String(50), default="0.1.0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)

    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    file_path: Mapped[str] = mapped_column(String(1024), default="")

    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.datetime.utcnow
    )
