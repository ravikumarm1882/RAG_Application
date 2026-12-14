"""Private chat transcripts. Each transaction sets its own PostgreSQL owner scope."""

from contextlib import contextmanager
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException, Query, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .google_login import token
from .workspaces import selected, settings


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)


class ChatState(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pinned: bool
    archived: bool


class Branch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    turn_id: int = Field(gt=0, le=2**63 - 1)
    include: bool = True


class Rating(BaseModel):
    feedback: Literal[-1, 1] | None


class Revision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    revision: str | None = Field(min_length=1, max_length=6000)


def require_chat(row):
    if not row:
        raise HTTPException(404, "Conversation not found.")
    return row


EXPIRED = "user_id=%s AND updated_at < now() - %s * interval '1 day'"


def expire(db, uid, days):
    if days:
        db.execute("DELETE FROM docgems.conversations WHERE " + EXPIRED, (uid, days))


class Conversations:
    def __init__(self, accounts, root):
        self.root = root
        self.accounts = accounts

    @contextmanager
    def scope(self, request, *, saving=False):
        session = token(request)
        if not session:
            raise HTTPException(401, "Sign in first.")
        with self.accounts.connection() as db:
            user = self.accounts.current(db, session, lock=True)
            uid = user["id"]
            if request.headers.get("x-docgems-account", str(uid)) != str(uid):
                raise HTTPException(401, "Account changed. Reload this page.")
            db.execute("SELECT set_config('docgems.account', %s, true)", (str(uid),))
            expire(db, uid, user["retention_days"])
            key = selected(request)
            if key != "default":
                settings(self.root / str(uid), key)
            # Require migration 007 before any scoped read or write.
            db.execute("SELECT workspace FROM docgems.conversations LIMIT 0")
            db.execute("SELECT set_config('docgems.workspace', %s, true)", (key,))
            yield db, None if saving and not user["history_enabled"] else uid

    def check(self, request, chat_id):
        with self.scope(request) as (db, uid):
            require_chat(db.execute("SELECT id FROM docgems.conversations WHERE user_id=%s AND id=%s",
                                    (uid, chat_id)).fetchone())

    def save(self, request, query, response):
        # Recheck the session after inference. A deleted chat cannot be recreated.
        with self.scope(request, saving=True) as (db, uid):
            if uid is None:
                return None, None
            chat_id = query.chat_id
            if chat_id is None:
                chat_id = uuid4()
                db.execute("INSERT INTO docgems.conversations(id,user_id,title) VALUES (%s,%s,%s)",
                           (chat_id, uid, query.question[:100].strip()))
            else:
                require_chat(db.execute(
                    "UPDATE docgems.conversations SET updated_at=clock_timestamp() "
                    "WHERE user_id=%s AND id=%s RETURNING id", (uid, chat_id)).fetchone())
            turn = db.execute("INSERT INTO docgems.turns(user_id,conversation_id,question,action,response) "
                              "VALUES (%s,%s,%s,%s,%s) RETURNING id",
                              (uid, chat_id, query.question, query.action, Jsonb(response))).fetchone()
            return chat_id, turn["id"]

    def register(self, app):
        @app.get("/v1/chats")
        def recent(request: Request, q: str = Query("", max_length=200)):
            with self.scope(request) as (db, uid):
                return db.execute("""
                    SELECT id,title,updated_at,pinned,archived,
                           updated_at + nullif((SELECT retention_days FROM docgems.profiles
                                                WHERE id=%s), 0) * interval '1 day' AS expires_at
                    FROM docgems.conversations c
                    WHERE user_id=%s AND (%s = '' OR strpos(lower(title),lower(%s)) > 0 OR EXISTS (
                        SELECT 1 FROM docgems.turns t WHERE t.user_id=c.user_id AND t.conversation_id=c.id
                        AND strpos(lower(concat_ws(' ',question,revision,
                            jsonb_path_query_array(response,'$.**.text')::text,
                            jsonb_path_query_array(response,'$.**.quote')::text,
                            jsonb_path_query_array(response,'$.**.file')::text)),lower(%s)) > 0
                    )) ORDER BY pinned DESC,updated_at DESC,id
                """, (uid, uid, q, q, q)).fetchall()

        @app.post("/v1/chats/{chat_id}/state")
        def state(request: Request, chat_id: UUID, change: ChatState):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "UPDATE docgems.conversations SET pinned=%s, archived=%s "
                    "WHERE user_id=%s AND id=%s RETURNING id",
                    (change.pinned, change.archived, uid, chat_id)).fetchone())

        @app.post("/v1/chats/{chat_id}/branch")
        def branch(request: Request, chat_id: UUID, change: Branch):
            with self.scope(request, saving=True) as (db, uid):
                if uid is None:
                    raise HTTPException(409, "Enable chat saving to branch.")
                new_id = uuid4()
                require_chat(db.execute("""
                    INSERT INTO docgems.conversations(id,user_id,title)
                    SELECT %s,c.user_id,left('Branch · ' || c.title,100)
                    FROM docgems.conversations c JOIN docgems.turns t
                    ON c.user_id=t.user_id AND c.id=t.conversation_id
                    WHERE c.user_id=%s AND c.id=%s AND t.id=%s RETURNING id
                """, (new_id, uid, chat_id, change.turn_id)).fetchone())
                db.execute("""
                    INSERT INTO docgems.turns(user_id,conversation_id,question,action,response,revision,created_at)
                    SELECT user_id,%s,question,action,response,revision,created_at FROM docgems.turns
                    WHERE user_id=%s AND conversation_id=%s AND id<=%s ORDER BY id
                """, (new_id, uid, chat_id, change.turn_id - int(not change.include)))
                return {"id": new_id}

        @app.post("/v1/chats/{chat_id}/turns/{turn_id}/feedback")
        def rate(request: Request, chat_id: UUID, turn_id: int, change: Rating):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "UPDATE docgems.turns SET feedback=%s WHERE user_id=%s AND conversation_id=%s "
                    "AND id=%s RETURNING feedback", (change.feedback, uid, chat_id, turn_id)).fetchone())

        @app.post("/v1/chats/{chat_id}/turns/{turn_id}/revision")
        def revise(request: Request, chat_id: UUID, turn_id: int, change: Revision):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "UPDATE docgems.turns SET revision=%s WHERE user_id=%s AND conversation_id=%s "
                    "AND id=%s AND action='ask' RETURNING revision",
                    (change.revision, uid, chat_id, turn_id)).fetchone())

        @app.get("/v1/chats/{chat_id}")
        def read(request: Request, chat_id: UUID):
            with self.scope(request) as (db, uid):
                chat = require_chat(db.execute(
                    "SELECT id,title FROM docgems.conversations WHERE user_id=%s AND id=%s",
                    (uid, chat_id)).fetchone())
                chat["turns"] = db.execute(
                    "SELECT id,feedback,revision,question,action,response,created_at FROM docgems.turns "
                    "WHERE user_id=%s AND conversation_id=%s ORDER BY id", (uid, chat_id)).fetchall()
                return chat

        @app.post("/v1/chats/{chat_id}/rename")
        def rename(request: Request, chat_id: UUID, change: Rename):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "UPDATE docgems.conversations SET title=%s WHERE user_id=%s AND id=%s RETURNING title",
                    (change.title, uid, chat_id)).fetchone())

        @app.post("/v1/chats/{chat_id}/delete")
        def delete(request: Request, chat_id: UUID):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "DELETE FROM docgems.conversations WHERE user_id=%s AND id=%s RETURNING id",
                    (uid, chat_id)).fetchone())
