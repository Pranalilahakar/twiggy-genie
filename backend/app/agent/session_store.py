import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from app.database import SessionLocal
from app.models import GenieSession

MAX_HISTORY_ITEMS = 30
MAX_HISTORY_BYTES = 64 * 1024
SESSION_RETENTION = timedelta(days=30)


class GenieSessionStoreError(RuntimeError):
    pass


class GenieSessionConflictError(GenieSessionStoreError):
    pass


class GenieSessionHistoryTooLargeError(GenieSessionStoreError):
    pass


def _serialized_size(history: list[dict[str, Any]]) -> int:
    try:
        serialized = json.dumps(
            history,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise GenieSessionStoreError(
            "Genie conversation history could not be serialized."
        ) from exc
    return len(serialized.encode("utf-8"))


def normalize_session_id(session_id: str | None) -> str | None:
    if session_id is None:
        return None
    if not isinstance(session_id, str) or len(session_id) != 36:
        raise ValueError("session_id must be a UUIDv4.")
    try:
        parsed = UUID(session_id)
    except ValueError as exc:
        raise ValueError("session_id must be a UUIDv4.") from exc
    if parsed.version != 4 or str(parsed) != session_id.lower():
        raise ValueError("session_id must be a UUIDv4.")
    return str(parsed)


def _is_user_turn_start(content: dict[str, Any]) -> bool:
    if content.get("role") != "user":
        return False
    parts = content.get("parts")
    return isinstance(parts, list) and any(
        isinstance(part, dict)
        and isinstance(part.get("text"), str)
        and bool(part["text"])
        for part in parts
    )


def _bounded_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(history, list) or not all(
        isinstance(item, dict) for item in history
    ):
        raise GenieSessionStoreError(
            "Genie conversation history is invalid."
        )

    if (
        len(history) <= MAX_HISTORY_ITEMS
        and _serialized_size(history) <= MAX_HISTORY_BYTES
    ):
        return history

    starts = [
        index
        for index, item in enumerate(history)
        if _is_user_turn_start(item)
    ]
    for start in starts:
        candidate = history[start:]
        if (
            len(candidate) <= MAX_HISTORY_ITEMS
            and _serialized_size(candidate) <= MAX_HISTORY_BYTES
        ):
            return candidate

    raise GenieSessionHistoryTooLargeError(
        "A complete Genie conversation turn exceeds the safe history limit."
    )


def load_genie_session(
    user_id: UUID,
    session_id: str,
) -> tuple[list[dict[str, Any]], str | None, datetime | None]:
    db = SessionLocal()
    try:
        record = (
            db.query(GenieSession)
            .filter(
                GenieSession.user_id == user_id,
                GenieSession.session_id == session_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if record is None:
            return [], None, None

        updated_at = record.updated_at
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - updated_at > SESSION_RETENTION:
            db.delete(record)
            db.commit()
            return [], None, None

        bounded_history = _bounded_history(record.history)
        return bounded_history, record.shown_preview_id, record.updated_at
    except SQLAlchemyError as exc:
        raise GenieSessionStoreError(
            "Genie conversation state could not be loaded."
        ) from exc
    finally:
        db.close()


def save_genie_session(
    user_id: UUID,
    session_id: str,
    history: list[dict[str, Any]],
    shown_preview_id: str | None,
    expected_updated_at: datetime | None,
) -> datetime:
    bounded_history = _bounded_history(history)
    db = SessionLocal()
    try:
        if expected_updated_at is None:
            statement = insert(GenieSession).values(
                user_id=user_id,
                session_id=session_id,
                history=bounded_history,
                shown_preview_id=shown_preview_id,
            )
            result = db.execute(
                statement.on_conflict_do_nothing(
                    constraint="uq_genie_sessions_user_session",
                ).returning(GenieSession.updated_at)
            )
            saved_at = result.scalar_one_or_none()
        else:
            result = db.execute(
                update(GenieSession)
                .where(
                    GenieSession.user_id == user_id,
                    GenieSession.session_id == session_id,
                    GenieSession.updated_at == expected_updated_at,
                )
                .values(
                    history=bounded_history,
                    shown_preview_id=shown_preview_id,
                    updated_at=func.clock_timestamp(),
                )
                .returning(GenieSession.updated_at)
            )
            saved_at = result.scalar_one_or_none()

        if saved_at is None:
            db.rollback()
            raise GenieSessionConflictError(
                "Genie conversation changed during this turn."
            )
        db.commit()
        return saved_at
    except GenieSessionConflictError:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise GenieSessionStoreError(
            "Genie conversation state could not be saved."
        ) from exc
    finally:
        db.close()


def delete_genie_session(user_id: UUID, session_id: str) -> bool:
    db = SessionLocal()
    try:
        deleted = (
            db.query(GenieSession)
            .filter(
                GenieSession.user_id == user_id,
                GenieSession.session_id == session_id,
            )
            .delete(synchronize_session=False)
        )
        db.commit()
        return deleted > 0
    except SQLAlchemyError as exc:
        db.rollback()
        raise GenieSessionStoreError(
            "Genie conversation state could not be cleared."
        ) from exc
    finally:
        db.close()
