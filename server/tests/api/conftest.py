"""Shared fixtures for API contract, error, and logging tests."""

from __future__ import annotations

from collections.abc import Iterator
from io import StringIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import CorrelationIdMiddleware, RequestLoggingMiddleware
from app.main import app


@pytest.fixture()
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def probe_app() -> FastAPI:
    """Build a minimal app with the same middleware and handlers as the production app."""
    application = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    application.add_middleware(RequestLoggingMiddleware)
    application.add_middleware(CorrelationIdMiddleware)
    register_exception_handlers(application)
    return application


@pytest.fixture()
def log_buffer() -> Iterator[StringIO]:
    buffer = StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        yield buffer
    finally:
        configure_logging("INFO")
