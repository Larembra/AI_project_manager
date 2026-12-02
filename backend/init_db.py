import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

import asyncio
from sqlalchemy import text
from app.database import engine, Base, async_session
from app.models import *
from app.models.user import User, PlatformRole
from app.utils.security import hash_password
from app.config import settings


async def apply_migrations(conn):
    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    await conn.execute(text("ALTER TABLE ai_conversation_messages ADD COLUMN IF NOT EXISTS turn_id UUID"))
    await conn.execute(text("ALTER TABLE ai_conversation_messages ADD COLUMN IF NOT EXISTS model VARCHAR(200)"))
    await conn.execute(text("ALTER TABLE ai_conversations ADD COLUMN IF NOT EXISTS active_turn_id UUID"))
    await conn.execute(text("CREATE TABLE IF NOT EXISTS ai_turns (id UUID PRIMARY KEY, conversation_id UUID NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE, parent_turn_id UUID REFERENCES ai_turns(id) ON DELETE CASCADE, created_at TIMESTAMPTZ NOT NULL DEFAULT now())"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_turns_conversation_id ON ai_turns (conversation_id)"))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_turns_parent_turn_id ON ai_turns (parent_turn_id)"))
    await conn.execute(text("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM ai_turns) OR EXISTS (SELECT 1 FROM ai_conversation_messages WHERE turn_id IS NULL) THEN
                WITH missing AS (
                    SELECT id, conversation_id,
                           sum(CASE WHEN role = 'user' THEN 1 ELSE 0 END) OVER (PARTITION BY conversation_id ORDER BY created_at, id) AS turn_number
                    FROM ai_conversation_messages WHERE turn_id IS NULL
                ), generated AS (
                    SELECT conversation_id, turn_number, gen_random_uuid() AS new_turn_id FROM missing GROUP BY conversation_id, turn_number
                )
                UPDATE ai_conversation_messages m SET turn_id = g.new_turn_id
                FROM missing x JOIN generated g USING (conversation_id, turn_number) WHERE m.id = x.id;
            END IF;
        END $$
    """))
    await conn.execute(text("""
        WITH turns AS (
            SELECT DISTINCT ON (conversation_id, turn_id) conversation_id, turn_id, min(created_at) OVER (PARTITION BY conversation_id, turn_id) AS created_at
            FROM ai_conversation_messages WHERE turn_id IS NOT NULL ORDER BY conversation_id, turn_id, created_at
        ), sequenced AS (
            SELECT conversation_id, turn_id, created_at, lag(turn_id) OVER (PARTITION BY conversation_id ORDER BY created_at, turn_id) AS parent_id
            FROM turns
        )
        INSERT INTO ai_turns (id, conversation_id, parent_turn_id, created_at)
        SELECT turn_id, conversation_id, parent_id, created_at FROM sequenced
        ON CONFLICT (id) DO NOTHING
    """))
    await conn.execute(text("""
        UPDATE ai_conversations c SET active_turn_id = latest.turn_id FROM (
            SELECT DISTINCT ON (conversation_id) conversation_id, id AS turn_id
            FROM ai_turns ORDER BY conversation_id, created_at DESC, id DESC
        ) latest WHERE c.id = latest.conversation_id AND c.active_turn_id IS NULL
    """))
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ai_conversation_messages_turn_id ON ai_conversation_messages (turn_id)"))
    await conn.execute(text("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS via_agent BOOLEAN NOT NULL DEFAULT FALSE"))
    await conn.execute(
        text(
            """
            DO $$
            BEGIN
                CREATE TYPE organizationcategory AS ENUM (
                    'it','marketing','hr','finance','sales','education','healthcare','nonprofit','other'
                );
            EXCEPTION
                WHEN duplicate_object THEN null;
            END $$;
            """
        )
    )
    await conn.execute(
        text(
            """
            ALTER TABLE organizations
                ADD COLUMN IF NOT EXISTS category organizationcategory NOT NULL DEFAULT 'other',
                ADD COLUMN IF NOT EXISTS data JSONB;
            """
        )
    )
    await conn.execute(
        text(
            """
            ALTER TABLE board_columns
                ADD COLUMN IF NOT EXISTS is_confirmed BOOLEAN NOT NULL DEFAULT FALSE;
            """
        )
    )
    await conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS audit_logs (
                id UUID PRIMARY KEY,
                organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                action VARCHAR NOT NULL,
                entity_type VARCHAR NOT NULL,
                entity_id VARCHAR,
                details VARCHAR,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL
            );
            """
        )
    )
    statements = [
        """
        CREATE TABLE IF NOT EXISTS ai_agent_steps (
            id UUID PRIMARY KEY,
            conversation_id UUID NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
            turn_id UUID NOT NULL,
            step_index INTEGER NOT NULL,
            model VARCHAR(200) NOT NULL,
            raw_parts JSONB NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_ai_agent_steps_conversation_id ON ai_agent_steps (conversation_id)",
        "CREATE INDEX IF NOT EXISTS ix_ai_agent_steps_turn_id ON ai_agent_steps (turn_id)",
        """
        CREATE TABLE IF NOT EXISTS ai_tool_calls (
            id UUID PRIMARY KEY,
            step_id UUID NOT NULL REFERENCES ai_agent_steps(id) ON DELETE CASCADE,
            conversation_id UUID NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
            project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
            call_index INTEGER NOT NULL,
            name VARCHAR(100) NOT NULL,
            args JSONB NOT NULL,
            result JSONB,
            status VARCHAR(30) NOT NULL,
            risk VARCHAR(20) NOT NULL,
            summary VARCHAR(500) NOT NULL,
            error_code VARCHAR(100),
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            executed_at TIMESTAMP WITH TIME ZONE,
            resolved_by UUID REFERENCES users(id) ON DELETE SET NULL,
            resolved_at TIMESTAMP WITH TIME ZONE,
            expires_at TIMESTAMP WITH TIME ZONE
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_ai_tool_calls_step_id ON ai_tool_calls (step_id)",
        "CREATE INDEX IF NOT EXISTS ix_ai_tool_calls_conversation_id ON ai_tool_calls (conversation_id)",
        "CREATE INDEX IF NOT EXISTS ix_ai_tool_calls_user_id ON ai_tool_calls (user_id)",
        "CREATE INDEX IF NOT EXISTS ix_ai_tool_calls_status ON ai_tool_calls (status)",
        """
        CREATE TABLE IF NOT EXISTS project_integrations (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            provider VARCHAR(30) NOT NULL,
            repo_owner VARCHAR(100) NOT NULL,
            repo_name VARCHAR(100) NOT NULL,
            token_encrypted VARCHAR(2000),
            token_last4 VARCHAR(4),
            created_by UUID REFERENCES users(id) ON DELETE SET NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_project_integrations_project_provider UNIQUE (project_id, provider)
        )
        """,
        "CREATE INDEX IF NOT EXISTS ix_project_integrations_project_id ON project_integrations (project_id)",
        """
        CREATE TABLE IF NOT EXISTS org_roles (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            description TEXT,
            can_manage_roles BOOLEAN NOT NULL DEFAULT FALSE,
            can_create_projects BOOLEAN NOT NULL DEFAULT FALSE,
            can_edit_tasks BOOLEAN NOT NULL DEFAULT TRUE,
            can_approve_tasks BOOLEAN NOT NULL DEFAULT FALSE,
            can_view_org_analytics BOOLEAN NOT NULL DEFAULT FALSE,
            can_manage_members BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        """
        ALTER TABLE members
            ADD COLUMN IF NOT EXISTS custom_role_id UUID REFERENCES org_roles(id) ON DELETE SET NULL
        """,
        """
        CREATE TABLE IF NOT EXISTS projects (
            id UUID PRIMARY KEY,
            organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
            name VARCHAR(200) NOT NULL,
            description TEXT,
            category VARCHAR(50) NOT NULL DEFAULT 'development',
            status VARCHAR(30) NOT NULL DEFAULT 'active',
            budget NUMERIC(14, 2) NOT NULL DEFAULT 0.0,
            start_date DATE,
            end_date DATE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_members (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role_in_project VARCHAR(100) NOT NULL DEFAULT 'Исполнитель',
            joined_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_tasks (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title VARCHAR(250) NOT NULL,
            description TEXT,
            status VARCHAR(30) NOT NULL DEFAULT 'todo',
            priority VARCHAR(20) NOT NULL DEFAULT 'medium',
            assignee_id UUID REFERENCES users(id) ON DELETE SET NULL,
            created_by_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            start_date DATE,
            due_date DATE,
            completed_at TIMESTAMP WITH TIME ZONE,
            revenue_impact NUMERIC(14, 2) NOT NULL DEFAULT 0.0,
            cost_impact NUMERIC(14, 2) NOT NULL DEFAULT 0.0,
            clients_acquired INTEGER NOT NULL DEFAULT 0,
            completion_comment TEXT,
            approval_status VARCHAR(30) NOT NULL DEFAULT 'none',
            approved_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            approval_comment TEXT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS project_documents (
            id UUID PRIMARY KEY,
            project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            content TEXT NOT NULL,
            category VARCHAR(50) NOT NULL DEFAULT 'general',
            author_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL
        )
        """,
        """
        ALTER TABLE boards
            ADD COLUMN IF NOT EXISTS project_id UUID REFERENCES projects(id) ON DELETE CASCADE
        """,
        """
        ALTER TABLE cards
            ADD COLUMN IF NOT EXISTS project_task_id UUID REFERENCES project_tasks(id) ON DELETE CASCADE
        """
    ]
    for stmt in statements:
        await conn.execute(text(stmt))
    await conn.execute(text(f"""CREATE TABLE IF NOT EXISTS document_chunks (
        id UUID PRIMARY KEY, document_id UUID NOT NULL REFERENCES project_documents(id) ON DELETE CASCADE,
        project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE, chunk_index INTEGER NOT NULL,
        content TEXT NOT NULL, core_start INTEGER NOT NULL, core_end INTEGER NOT NULL,
        overlap_left INTEGER NOT NULL DEFAULT 0, overlap_right INTEGER NOT NULL DEFAULT 0,
        embedding vector({max(1, min(settings.RAG_EMBEDDING_DIM, 2000))}),
        tsv tsvector GENERATED ALWAYS AS (to_tsvector('russian', content)) STORED,
        created_at TIMESTAMPTZ NOT NULL, UNIQUE (document_id, chunk_index))"""))
    for index_sql in ("CREATE INDEX IF NOT EXISTS ix_document_chunks_project_id ON document_chunks (project_id)", "CREATE INDEX IF NOT EXISTS ix_document_chunks_document_index ON document_chunks (document_id, chunk_index)", "CREATE INDEX IF NOT EXISTS ix_document_chunks_tsv ON document_chunks USING GIN (tsv)", "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding ON document_chunks USING HNSW (embedding vector_cosine_ops)"):
        await conn.execute(text(index_sql))


async def init():
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        await apply_migrations(conn)

    async with async_session() as session:
        from sqlalchemy import select
        result = await session.execute(select(User).where(User.username == "admin"))
        if not result.scalar_one_or_none():
            admin = User(
                email="admin@ocs.local",
                username="admin",
                hashed_password=hash_password("admin123"),
                full_name="Администратор",
                platform_role=PlatformRole.ADMIN,
            )
            session.add(admin)
            await session.commit()
            print("Admin user created: admin / admin123")
        else:
            print("Admin user already exists")


if __name__ == "__main__":
    asyncio.run(init())
