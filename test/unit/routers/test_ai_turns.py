import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app.models.ai_conversation import AITurn
from app.routers.ai_conversations import active_turn_ids, switch_turn, TurnSwitch
from test.factories import make_user
from test.fakes import FakeAsyncSession, FakeResult


@pytest.mark.asyncio
async def test_active_turn_ids_returns_root_to_leaf_order():
    root, middle, leaf = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db = FakeAsyncSession(results=[FakeResult(all_rows=[(leaf,), (middle,), (root,)])])
    conversation = SimpleNamespace(id=uuid.uuid4(), active_turn_id=leaf)

    assert await active_turn_ids(db, conversation) == [root, middle, leaf]


@pytest.mark.asyncio
async def test_active_turn_ids_empty_for_uninitialized_conversation():
    db = FakeAsyncSession()
    assert await active_turn_ids(db, SimpleNamespace(id=uuid.uuid4(), active_turn_id=None)) == []


@pytest.mark.asyncio
async def test_active_turn_ids_supports_legacy_test_conversation():
    assert await active_turn_ids(FakeAsyncSession(), SimpleNamespace(id=uuid.uuid4())) == []


@pytest.mark.asyncio
async def test_switch_turn_rejects_turn_from_other_conversation():
    conversation_id = uuid.uuid4()
    turn = SimpleNamespace(id=uuid.uuid4(), conversation_id=uuid.uuid4())
    db = FakeAsyncSession()
    db.get = AsyncMock(return_value=turn)
    with patch("app.routers.ai_conversations.owned_conversation", new=AsyncMock(return_value=SimpleNamespace(id=conversation_id))):
        with pytest.raises(HTTPException) as error:
            await switch_turn(conversation_id, TurnSwitch(turn_id=turn.id), make_user(), db)
    assert error.value.status_code == 404


def test_ai_turn_model_uses_turn_id_as_primary_key():
    assert AITurn.__tablename__ == "ai_turns"
    assert AITurn.__table__.c.id.primary_key
    assert AITurn.__table__.c.parent_turn_id.nullable


def test_turn_has_created_at_column():
    assert AITurn.__table__.c.created_at.type.timezone


def test_turn_conversation_and_parent_foreign_keys_cascade():
    foreign_keys = AITurn.__table__.c.conversation_id.foreign_keys | AITurn.__table__.c.parent_turn_id.foreign_keys
    assert len(foreign_keys) == 2
    assert all(key.ondelete == "CASCADE" for key in foreign_keys)
