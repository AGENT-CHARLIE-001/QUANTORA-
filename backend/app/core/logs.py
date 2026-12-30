"""Structured local logs. Events carry names, codes and times, never values from a request."""

import logging

import structlog


def configure() -> None:
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ]
    )
    # Its lines contain the raw path and query of every request.
    logging.getLogger("uvicorn.access").disabled = True
