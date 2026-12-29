import uuid
from datetime import datetime, timezone
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, delete
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models.ai_conversation import AIConversation, AIConversationMessage, AITurn
from app.models.ai_tool_call import AIToolCall
from app.models.ai_agent_step import AIAgentStep
from app.config import settings
from app.models.user import User
from app.utils.auth import get_current_user

router = APIRouter(prefix="/api/ai/conversations", tags=["ai-conversations"])


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    created_at: datetime
    turn_id: uuid.UUID | None = None

    class Config:
        from_attributes = True


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    actions: list[dict] = []
    tool_calls: list[dict] = []
    steps: list[dict] = []
    branches: dict = {}


class TurnSwitch(BaseModel):
    turn_id: uuid.UUID


async def owned_conversation(db: AsyncSession, user: User, conversation_id: uuid.UUID) -> AIConversation:
    result = await db.execute(select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.user_id == user.id))
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=404, detail="Диалог не найден")
    return conversation


async def active_turn_ids(db: AsyncSession, conversation: AIConversation) -> list[uuid.UUID]:
    active_turn_id = getattr(conversation, "active_turn_id", None)
    if not active_turn_id:
        return []
    result = await db.execute(text("WITH RECURSIVE path AS (SELECT id, parent_turn_id FROM ai_turns WHERE id = :turn_id AND conversation_id = :conversation_id UNION ALL SELECT t.id, t.parent_turn_id FROM ai_turns t JOIN path p ON t.id = p.parent_turn_id WHERE t.conversation_id = :conversation_id) SELECT id FROM path"), {"turn_id": active_turn_id, "conversation_id": conversation.id})
    return list(reversed([row[0] for row in result.all()]))


@router.get("", response_model=list[ConversationOut])
async def list_conversations(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(AIConversation).where(AIConversation.user_id == user.id).order_by(AIConversation.updated_at.desc()))
    return result.scalars().all()


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(data: ConversationCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if data.title and data.title.strip():
        title = data.title.strip()
    else:
        result = await db.execute(select(func.count()).select_from(AIConversation).where(AIConversation.user_id == user.id))
        title = f"Диалог {result.scalar_one() + 1}"
    conversation = AIConversation(user_id=user.id, title=title)
    db.add(conversation)
    await db.flush()
    await db.refresh(conversation)
    return conversation


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    conversation = await owned_conversation(db, user, conversation_id)
    turn_ids = await active_turn_ids(db, conversation)
    result = await db.execute(select(AIConversationMessage).where(AIConversationMessage.conversation_id == conversation.id, AIConversationMessage.turn_id.in_(turn_ids)).order_by(AIConversationMessage.created_at.desc(), AIConversationMessage.id.desc()).limit(settings.AI_HISTORY_MAX_LIMIT))
    action_result = await db.execute(select(AIToolCall, AIAgentStep.turn_id).join(AIAgentStep, AIAgentStep.id == AIToolCall.step_id).where(AIToolCall.conversation_id == conversation.id, AIToolCall.user_id == user.id, AIToolCall.status == "pending_confirmation", AIAgentStep.turn_id.in_(turn_ids)).order_by(AIToolCall.created_at))
    tool_result = await db.execute(select(AIToolCall, AIAgentStep.turn_id).join(AIAgentStep, AIAgentStep.id == AIToolCall.step_id).where(AIToolCall.conversation_id == conversation.id, AIToolCall.user_id == user.id, AIAgentStep.turn_id.in_(turn_ids)).order_by(AIToolCall.created_at.desc()).limit(40))
    step_result = await db.execute(select(AIAgentStep).where(AIAgentStep.conversation_id == conversation.id, AIAgentStep.turn_id.in_(turn_ids)).order_by(AIAgentStep.created_at.desc()).limit(20))
    branches = {}
    for turn_id in turn_ids:
        siblings = await db.execute(select(AITurn.id, AITurn.created_at).join(AIConversationMessage, AIConversationMessage.turn_id == AITurn.id).where(AITurn.conversation_id == conversation.id, AIConversationMessage.role == "user", AITurn.parent_turn_id == select(AITurn.parent_turn_id).where(AITurn.id == turn_id).scalar_subquery()).distinct().order_by(AITurn.created_at))
        ids = [str(row[0]) for row in siblings.all()]
        if len(ids) > 1:
            branches[str(turn_id)] = {"ids": ids, "index": ids.index(str(turn_id))}
    return {
        "id": conversation.id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "messages": result.scalars().all()[::-1],
        "actions": [{"id": str(action.id), "name": action.name, "summary": action.summary, "status": action.status, "args": action.args or {}, "turn_id": str(turn_id)} for action, turn_id in action_result.all()],
        "tool_calls": [{"id": str(call.id), "name": call.name, "summary": call.summary, "status": call.status, "args": call.args or {}, "result": call.result, "turn_id": str(turn_id)} for call, turn_id in reversed(tool_result.all())],
        "steps": [{"id": str(step.id), "turn_id": str(step.turn_id), "step_index": step.step_index, "model": step.model, "raw_parts": step.raw_parts} for step in reversed(step_result.scalars().all())],
        "branches": branches,
    }


@router.patch("/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(conversation_id: uuid.UUID, data: ConversationRename, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    conversation = await owned_conversation(db, user, conversation_id)
    conversation.title = data.title.strip()
    conversation.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(conversation)
    return conversation


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    conversation = await owned_conversation(db, user, conversation_id)
    await db.delete(conversation)


@router.post("/{conversation_id}/switch", status_code=status.HTTP_204_NO_CONTENT)
async def switch_turn(conversation_id: uuid.UUID, data: TurnSwitch, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    conversation = await owned_conversation(db, user, conversation_id)
    turn_id = data.turn_id
    turn = await db.get(AITurn, turn_id)
    if not turn or turn.conversation_id != conversation.id:
        raise HTTPException(status_code=404, detail="Ход диалога не найден")
    current = turn
    while True:
        child = await db.execute(select(AITurn).where(AITurn.conversation_id == conversation.id, AITurn.parent_turn_id == current.id).order_by(AITurn.created_at.desc()).limit(1))
        newest = child.scalar_one_or_none()
        if not newest:
            break
        current = newest
    conversation.active_turn_id = current.id
    await db.flush()


async def add_message(db: AsyncSession, conversation: AIConversation, role: str, content: str, max_messages: int, turn_id: uuid.UUID | None = None, model: str | None = None) -> None:
    db.add(AIConversationMessage(conversation_id=conversation.id, role=role, content=content, turn_id=turn_id, model=model))
    conversation.updated_at = datetime.now(timezone.utc)
    await db.flush()
