"""Private chat transcripts. Each transaction sets its own PostgreSQL owner scope."""

from contextlib import contextmanager
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .google_login import token


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)


def require_chat(row):
    if not row:
        raise HTTPException(404, "Conversation not found.")
    return row


def expire(db, uid, days):
    if days:
        db.execute("DELETE FROM docgems.conversations WHERE user_id=%s "
                   "AND updated_at < now() - %s * interval '1 day'", (uid, days))


class Conversations:
    def __init__(self, accounts):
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
            yield db, None if saving and not user["history_enabled"] else uid

    def check(self, request, chat_id):
        with self.scope(request) as (db, uid):
            require_chat(db.execute("SELECT id FROM docgems.conversations WHERE user_id=%s AND id=%s",
                                    (uid, chat_id)).fetchone())

    def save(self, request, query, response):
        # Recheck the session after inference. A deleted chat cannot be recreated.
        with self.scope(request, saving=True) as (db, uid):
            if uid is None:
                return None
            chat_id = query.chat_id
            if chat_id is None:
                chat_id = uuid4()
                db.execute("INSERT INTO docgems.conversations(id,user_id,title) VALUES (%s,%s,%s)",
                           (chat_id, uid, query.question[:100].strip()))
            else:
                require_chat(db.execute(
                    "UPDATE docgems.conversations SET updated_at=clock_timestamp() "
                    "WHERE user_id=%s AND id=%s RETURNING id", (uid, chat_id)).fetchone())
            db.execute("INSERT INTO docgems.turns(user_id,conversation_id,question,action,response) "
                       "VALUES (%s,%s,%s,%s,%s)",
                       (uid, chat_id, query.question, query.action, Jsonb(response)))
            return chat_id

    def register(self, app):
        @app.get("/v1/chats")
        def recent(request: Request):
            with self.scope(request) as (db, uid):
                return db.execute("SELECT id,title,updated_at FROM docgems.conversations "
                                  "WHERE user_id=%s ORDER BY updated_at DESC,id", (uid,)).fetchall()

        @app.get("/v1/chats/{chat_id}")
        def read(request: Request, chat_id: UUID):
            with self.scope(request) as (db, uid):
                chat = require_chat(db.execute(
                    "SELECT id,title FROM docgems.conversations WHERE user_id=%s AND id=%s",
                    (uid, chat_id)).fetchone())
                chat["turns"] = db.execute(
                    "SELECT question,action,response,created_at FROM docgems.turns "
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
