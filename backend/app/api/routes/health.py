import logging

import redis
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.redis import get_redis
from app.schemas.task_health import TasksHealth
from app.services import task_health_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health() -> dict[str, str]:
    """Application liveness check."""
    settings = get_settings()
    return {"status": "ok", "app": settings.app_name, "environment": settings.environment}


@router.get("/db")
def health_db(db: Session = Depends(get_db)) -> dict[str, str]:
    """Database connectivity check."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        # Log the error type only; connection errors can contain credentials.
        logger.error("Database health check failed", exc_info=False)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "database": "unreachable"},
        )
    return {"status": "ok", "database": "connected"}


@router.get("/redis")
def health_redis() -> dict[str, str]:
    """Redis (background task broker) connectivity check."""
    try:
        get_redis().ping()
    except redis.RedisError:
        # Log the error type only; connection errors can contain the URL.
        logger.error("Redis health check failed", exc_info=False)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "redis": "unreachable"},
        )
    return {"status": "ok", "redis": "connected"}


@router.get("/tasks", response_model=TasksHealth)
def health_tasks() -> TasksHealth:
    """Background task health: last outcome of each task and whether a scheduled task is
    overdue (no success for over two intervals, e.g. the worker or beat stopped)."""
    try:
        return task_health_service.get_tasks_health()
    except redis.RedisError:
        logger.error("Task health check failed: Redis unreachable", exc_info=False)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "redis": "unreachable"},
        )
