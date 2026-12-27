import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.agent.session_store import (
    MAX_HISTORY_BYTES,
    SESSION_RETENTION,
    GenieSessionConflictError,
    GenieSessionHistoryTooLargeError,
    delete_genie_session,
    load_genie_session,
    normalize_session_id,
    save_genie_session,
)
from app.config import Settings
from app.database import SessionLocal, create_app_engine
from app.evals.runner import INTENTS_FILE
from app.models import GenieSession, User


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PACKAGED_DATASET = (
    REPOSITORY_ROOT
    / "backend"
    / "data"
    / "raw"
    / "twiggy_genie_v1"
)
SOURCE_DATASET = (
    REPOSITORY_ROOT
    / "data"
    / "raw"
    / "twiggy_genie_v1"
)


@pytest.fixture
def genie_session_user():
    user = User(id=uuid4(), token_hash=str(uuid4()))
    db = SessionLocal()
    try:
        db.add(user)
        db.commit()
        user_id = user.id
    finally:
        db.close()

    yield user_id

    db = SessionLocal()
    try:
        db.query(User).filter(User.id == user_id).delete(
            synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


def test_packaged_datasets_are_exact_original_copies_with_expected_counts():
    filenames = {
        "restaurants.csv",
        "restaurants.json",
        "dishes.csv",
        "dishes.json",
        "intents.json",
        "README.md",
    }
    assert {path.name for path in PACKAGED_DATASET.iterdir()} == filenames
    for filename in filenames:
        source_hash = hashlib.sha256(
            (SOURCE_DATASET / filename).read_bytes()
        ).digest()
        packaged_hash = hashlib.sha256(
            (PACKAGED_DATASET / filename).read_bytes()
        ).digest()
        assert packaged_hash == source_hash

    restaurants = json.loads(
        (PACKAGED_DATASET / "restaurants.json").read_text(encoding="utf-8")
    )
    dishes = json.loads(
        (PACKAGED_DATASET / "dishes.json").read_text(encoding="utf-8")
    )
    intents = json.loads(
        (PACKAGED_DATASET / "intents.json").read_text(encoding="utf-8")
    )
    assert len(restaurants) == 120
    assert len(dishes) == 3000
    assert len(intents) == 40
    assert INTENTS_FILE == PACKAGED_DATASET / "intents.json"


def test_cors_origins_require_exact_origins_and_https_in_production():
    production = Settings(
        DATABASE_URL="postgresql+psycopg://localhost/twiggy_genie_test_db",
        APP_ENV="production",
        CORS_ORIGINS="https://twiggy.example",
    )
    assert production.cors_origins == ["https://twiggy.example"]
    trailing_slash = Settings(
        DATABASE_URL="postgresql+psycopg://localhost/twiggy_genie_test_db",
        APP_ENV="production",
        CORS_ORIGINS="https://twiggy.example/",
    )
    assert trailing_slash.cors_origins == ["https://twiggy.example"]

    with pytest.raises(ValueError, match="exact HTTP"):
        Settings(
            DATABASE_URL="postgresql+psycopg://localhost/twiggy_genie_test_db",
            APP_ENV="production",
            CORS_ORIGINS="*",
        ).cors_origins

    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            DATABASE_URL="postgresql+psycopg://localhost/twiggy_genie_test_db",
            APP_ENV="production",
            CORS_ORIGINS="http://twiggy.example",
        ).cors_origins


def test_production_database_uses_nullpool_and_local_defaults_are_unchanged():
    from sqlalchemy.pool import NullPool

    production_engine = create_app_engine(
        "postgresql+psycopg://localhost/twiggy_genie_test_db",
        debug=False,
        app_env="production",
    )
    assert isinstance(production_engine.pool, NullPool)
    production_engine.dispose()

    local_engine = create_app_engine(
        "postgresql+psycopg://localhost/twiggy_genie_test_db",
        debug=True,
        app_env="development",
    )
    assert local_engine.pool.size() == 5
    assert local_engine.pool._max_overflow == 10
    local_engine.dispose()

def test_genie_session_state_is_persisted_and_isolated_by_user():
    users = []
    db = SessionLocal()
    try:
        for _ in range(2):
            user = User(id=uuid4(), token_hash=str(uuid4()))
            db.add(user)
            users.append(user)
        db.commit()

        save_genie_session(
            users[0].id,
            "shared-session-name",
            [{"role": "user", "parts": [{"text": str(index)}]} for index in range(35)],
            "preview-for-first-user",
            expected_updated_at=None,
        )
        save_genie_session(
            users[0].id,
            "another-session",
            [{"role": "user", "parts": [{"text": "separate session"}]}],
            None,
            expected_updated_at=None,
        )
        save_genie_session(
            users[1].id,
            "shared-session-name",
            [{"role": "user", "parts": [{"text": "second user"}]}],
            None,
            expected_updated_at=None,
        )

        first_history, first_preview, _ = load_genie_session(
            users[0].id,
            "shared-session-name",
        )
        second_history, second_preview, _ = load_genie_session(
            users[1].id,
            "shared-session-name",
        )
        assert len(first_history) == 30
        assert first_history[0]["parts"][0]["text"] == "5"
        assert first_preview == "preview-for-first-user"
        assert second_history[0]["parts"][0]["text"] == "second user"
        assert second_preview is None
        assert (
            load_genie_session(users[0].id, "another-session")[0][0]["parts"][0][
                "text"
            ]
            == "separate session"
        )
        assert delete_genie_session(users[0].id, "shared-session-name")
        assert not delete_genie_session(users[0].id, "shared-session-name")
        assert load_genie_session(users[1].id, "shared-session-name")[0] == second_history
    finally:
        db.query(User).filter(User.id.in_([user.id for user in users])).delete(
            synchronize_session=False
        )
        db.commit()
        db.close()


def test_genie_history_size_limit_discards_only_complete_old_turns(
    genie_session_user,
):
    session_id = str(uuid4())
    history = []
    for index in range(4):
        history.extend(
            [
                {
                    "role": "user",
                    "parts": [{"text": f"turn-{index} " + "x" * 17000}],
                },
                {"role": "model", "parts": [{"text": "ack"}]},
            ]
        )

    saved_at = save_genie_session(
        genie_session_user,
        session_id,
        history,
        None,
        expected_updated_at=None,
    )
    bounded, _, revision = load_genie_session(genie_session_user, session_id)

    assert len(bounded) == 6
    assert bounded[0]["parts"][0]["text"].startswith("turn-1 ")
    assert revision == saved_at
    assert len(json.dumps(bounded, ensure_ascii=False).encode("utf-8")) <= (
        MAX_HISTORY_BYTES
    )


def test_genie_rejects_a_single_history_turn_larger_than_the_limit(
    genie_session_user,
):
    oversized = [
        {
            "role": "user",
            "parts": [{"text": "x" * (MAX_HISTORY_BYTES + 1)}],
        }
    ]

    with pytest.raises(GenieSessionHistoryTooLargeError):
        save_genie_session(
            genie_session_user,
            str(uuid4()),
            oversized,
            None,
            expected_updated_at=None,
        )


def test_expired_genie_session_is_removed_without_touching_other_users(
    genie_session_user,
):
    session_id = str(uuid4())
    keep_session_id = str(uuid4())
    other_user = User(id=uuid4(), token_hash=str(uuid4()))
    db = SessionLocal()
    try:
        db.add(other_user)
        db.commit()
        other_user_id = other_user.id
    finally:
        db.close()

    history = [{"role": "user", "parts": [{"text": "hello"}]}]
    save_genie_session(
        genie_session_user,
        session_id,
        history,
        "preview-a",
        expected_updated_at=None,
    )
    save_genie_session(
        genie_session_user,
        keep_session_id,
        history,
        None,
        expected_updated_at=None,
    )
    save_genie_session(
        other_user_id,
        session_id,
        history,
        "preview-b",
        expected_updated_at=None,
    )

    db = SessionLocal()
    try:
        record = (
            db.query(GenieSession)
            .filter(
                GenieSession.user_id == genie_session_user,
                GenieSession.session_id == session_id,
            )
            .one()
        )
        record.updated_at = (
            datetime.now(timezone.utc)
            - SESSION_RETENTION
            - timedelta(seconds=1)
        )
        db.commit()
    finally:
        db.close()

    assert load_genie_session(genie_session_user, session_id) == (
        [],
        None,
        None,
    )
    assert load_genie_session(genie_session_user, keep_session_id)[0] == history
    assert load_genie_session(other_user_id, session_id)[1] == "preview-b"

    db = SessionLocal()
    try:
        db.query(User).filter(User.id == other_user_id).delete(
            synchronize_session=False
        )
        db.commit()
    finally:
        db.close()


def test_genie_session_optimistic_update_rejects_stale_writes(
    genie_session_user,
):
    session_id = str(uuid4())
    initial_history = [{"role": "user", "parts": [{"text": "first"}]}]
    initial_revision = save_genie_session(
        genie_session_user,
        session_id,
        initial_history,
        None,
        expected_updated_at=None,
    )
    new_history = [{"role": "user", "parts": [{"text": "second"}]}]
    current_revision = save_genie_session(
        genie_session_user,
        session_id,
        new_history,
        None,
        expected_updated_at=initial_revision,
    )

    with pytest.raises(GenieSessionConflictError):
        save_genie_session(
            genie_session_user,
            session_id,
            [{"role": "user", "parts": [{"text": "stale"}]}],
            None,
            expected_updated_at=initial_revision,
        )

    persisted, _, revision = load_genie_session(genie_session_user, session_id)
    assert persisted == new_history
    assert revision == current_revision


def test_session_id_policy_accepts_canonical_uuid4_only():
    valid_session_id = str(uuid4())

    assert normalize_session_id(valid_session_id) == valid_session_id
    assert normalize_session_id(valid_session_id.upper()) == valid_session_id
    assert normalize_session_id(None) is None
    for invalid_session_id in (
        "session-1",
        "ghp_" + "A" * 36,
        "123e4567-e89b-12d3-a456-426614174000",
    ):
        with pytest.raises(ValueError):
            normalize_session_id(invalid_session_id)
