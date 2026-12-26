"""Private chat transcripts. Each transaction sets its own PostgreSQL owner scope."""

from contextlib import contextmanager
from datetime import datetime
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


def searchable(value):
    if isinstance(value, list):
        for item in value:
            yield from searchable(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in ("text", "quote", "file") and isinstance(item, str):
                yield item
            else:
                yield from searchable(item)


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
        self.crypto = accounts.crypto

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
            if key.startswith("org-"):
                from .teams import access as team_access
                team_access(db, uid, key)
            elif key != "default":
                settings(self.root / str(uid), key)
            # Require migration 007 before any scoped read or write.
            db.execute("SELECT workspace FROM docgems.conversations LIMIT 0")
            db.execute("SELECT set_config('docgems.workspace', %s, true)", (key,))
            yield db, None if saving and not user["history_enabled"] else uid

    def check(self, request, chat_id):
        with self.scope(request) as (db, uid):
            require_chat(db.execute("SELECT id FROM docgems.conversations WHERE user_id=%s AND id=%s",
                                    (uid, chat_id)).fetchone())

    def create(self, db, uid, chat_id, title):
        fields = self.crypto.protect("conversations", uid, chat_id, dict(title=title))
        db.execute("INSERT INTO docgems.conversations(id,user_id,title,protected) VALUES (%s,%s,%s,%s)",
                   (chat_id, uid, fields["title"], fields["protected"]))

    def append(self, db, uid, chat_id, turn):
        turn_id = db.execute("SELECT nextval('docgems.turns_id_seq') AS id").fetchone()["id"]
        fields = self.crypto.protect("turns", uid, f"{chat_id}/{turn_id}", turn)
        db.execute("""
            INSERT INTO docgems.turns(id,user_id,conversation_id,question,action,response,revision,created_at,protected)
            OVERRIDING SYSTEM VALUE VALUES (%s,%s,%s,%s,%s,%s,%s,coalesce(%s,clock_timestamp()),%s)
        """, (turn_id, uid, chat_id, fields["question"], turn["action"], Jsonb(fields["response"]),
              fields["revision"], turn.get("created_at"), fields["protected"]))
        return turn_id

    def save(self, request, query, response):
        # Recheck the session after inference. A deleted chat cannot be recreated.
        with self.scope(request, saving=True) as (db, uid):
            from .preferences import read
            initial = getattr(request.state, "preferences", None)
            # Respect a switch to temporary replies even if made during inference.
            if query.temporary or (initial and (initial.temporary or
                                                (uid and read(db, uid, self.crypto)[0].temporary))):
                request.state.temporary = True
                return None, None
            if uid is None:
                return None, None
            chat_id = query.chat_id
            if chat_id is None:
                chat_id = uuid4()
                self.create(db, uid, chat_id, query.question[:100].strip())
            else:
                require_chat(db.execute(
                    "UPDATE docgems.conversations SET updated_at=clock_timestamp() "
                    "WHERE user_id=%s AND id=%s RETURNING id", (uid, chat_id)).fetchone())
            turn_id = self.append(db, uid, chat_id, dict(question=query.question, action=query.action,
                                                        response=response, revision=None, selected_files=query.files))
            return chat_id, turn_id

    def register(self, app):
        @app.get("/v1/chats")
        def recent(request: Request, q: str = Query("", max_length=200), context: bool = False,
                   page_size: int | None = Query(None, ge=1, le=100), offset: int = Query(0, ge=0),
                   archived: bool | None = None, since: datetime | None = None, newest: bool = False):
            with self.scope(request) as (db, uid):
                # Preserve the original list response unless a caller opts into pagination.
                # Encrypted text matches must be evaluated before slicing.
                conditions = "user_id=%s AND workspace=%s"
                params = [uid, uid, selected(request)]
                if archived is not None:
                    conditions += " AND archived=%s"
                    params.append(archived)
                if since is not None:
                    conditions += " AND updated_at >= %s"
                    params.append(since)
                order = "updated_at DESC,id" if newest else "pinned DESC,updated_at DESC,id"
                statement = """
                    SELECT id,title,protected,updated_at,pinned,archived,
                           updated_at + nullif((SELECT retention_days FROM docgems.profiles
                                                WHERE id=%s), 0) * interval '1 day' AS expires_at
                    FROM docgems.conversations WHERE """ + conditions + " ORDER BY " + order
                total = None
                if page_size and not q:
                    total = db.execute("SELECT count(*) AS n FROM docgems.conversations WHERE " + conditions,
                                       params[1:]).fetchone()["n"]
                    statement += " LIMIT %s OFFSET %s"
                    params.extend([page_size, offset])
                chats = db.execute(statement, params).fetchall()
                if context and chats:
                    # The same workspace-scoped transaction and encryption policy apply to titles and turns.
                    latest = db.execute("""
                        SELECT latest.* FROM unnest(%s::uuid[]) AS requested(cid)
                        CROSS JOIN LATERAL (
                            SELECT id,conversation_id,protected,response
                            FROM docgems.turns WHERE user_id=%s AND conversation_id=requested.cid
                            ORDER BY id DESC LIMIT 1
                        ) latest
                    """, ([chat["id"] for chat in chats], uid))
                    by_id = {chat["id"]: chat for chat in chats}
                    for row in latest:
                        cid = row["conversation_id"]
                        if cid in by_id:
                            self.crypto.turn(uid, cid, row)
                            response = row["response"]
                            replay = response.get("replay") if isinstance(response, dict) else None
                            by_id[cid]["selected_files"] = row.get("selected_files") or (replay or {}).get("files")
                term = q.casefold()
                matches = set()
                for chat in chats:
                    self.crypto.reveal("conversations", uid, chat["id"], chat)
                    if term in chat["title"].casefold() or any(term in name.casefold() for name in chat.get("selected_files") or []):
                        matches.add(chat["id"])
                if len(matches) != len(chats):
                    with db.cursor(name="chat_search") as cursor:
                        cursor.itersize = 100
                        remaining = {chat["id"] for chat in chats} - matches
                        cursor.execute("SELECT id,conversation_id,protected,question,revision,response "
                                       "FROM docgems.turns WHERE user_id=%s AND conversation_id=ANY(%s::uuid[])",
                                       (uid, list(remaining)))
                        for row in cursor:
                            cid = row["conversation_id"]
                            if cid not in matches:
                                self.crypto.turn(uid, cid, row)
                                values = (row["question"], row["revision"] or "", *searchable(row["response"]))
                                if any(term in value.casefold() for value in values):
                                    matches.add(cid)
                                    remaining.discard(cid)
                                    if not remaining:
                                        break
                rows = [chat for chat in chats if chat["id"] in matches]
                if not page_size:
                    return rows
                if q:
                    total = len(rows)
                    rows = rows[offset:offset + page_size]
                return {"items": rows, "total": total}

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
                source = require_chat(db.execute("""
                    SELECT c.title,c.protected FROM docgems.conversations c JOIN docgems.turns t
                    ON c.user_id=t.user_id AND c.id=t.conversation_id
                    WHERE c.user_id=%s AND c.id=%s AND t.id=%s
                """, (uid, chat_id, change.turn_id)).fetchone())
                self.crypto.reveal("conversations", uid, chat_id, source)
                self.create(db, uid, new_id, ("Branch · " + source["title"])[:100])
                with db.cursor(name="branch_turns") as cursor:
                    cursor.itersize = 100
                    cursor.execute("SELECT id,question,action,response,revision,created_at,protected FROM docgems.turns "
                                   "WHERE user_id=%s AND conversation_id=%s AND id<=%s ORDER BY id",
                                   (uid, chat_id, change.turn_id - int(not change.include)))
                    for row in cursor:
                        self.append(db, uid, new_id, self.crypto.turn(uid, chat_id, row))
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
                row = require_chat(db.execute(
                    "SELECT id,question,response,revision,protected FROM docgems.turns WHERE user_id=%s "
                    "AND conversation_id=%s AND id=%s AND action='ask' FOR UPDATE",
                    (uid, chat_id, turn_id)).fetchone())
                self.crypto.turn(uid, chat_id, row)
                row["revision"] = change.revision
                fields = self.crypto.protect("turns", uid, f"{chat_id}/{turn_id}", row)
                db.execute("UPDATE docgems.turns SET revision=%s,protected=%s WHERE user_id=%s "
                           "AND conversation_id=%s AND id=%s",
                           (fields["revision"], fields["protected"], uid, chat_id, turn_id))
                return {"revision": change.revision}

        @app.get("/v1/chats/{chat_id}")
        def read(request: Request, chat_id: UUID):
            with self.scope(request) as (db, uid):
                chat = require_chat(db.execute(
                    "SELECT id,title,protected FROM docgems.conversations WHERE user_id=%s AND id=%s",
                    (uid, chat_id)).fetchone())
                chat["turns"] = db.execute(
                    "SELECT id,protected,feedback,revision,question,action,response,created_at FROM docgems.turns "
                    "WHERE user_id=%s AND conversation_id=%s ORDER BY id", (uid, chat_id)).fetchall()
                self.crypto.reveal("conversations", uid, chat_id, chat)
                for row in chat["turns"]:
                    self.crypto.turn(uid, chat_id, row)
                return chat

        @app.post("/v1/chats/{chat_id}/rename")
        def rename(request: Request, chat_id: UUID, change: Rename):
            with self.scope(request) as (db, uid):
                fields = self.crypto.protect("conversations", uid, chat_id, dict(title=change.title))
                require_chat(db.execute(
                    "UPDATE docgems.conversations SET title=%s,protected=%s WHERE user_id=%s AND id=%s RETURNING id",
                    (fields["title"], fields["protected"], uid, chat_id)).fetchone())
                return {"title": change.title}

        @app.post("/v1/chats/{chat_id}/delete")
        def delete(request: Request, chat_id: UUID):
            with self.scope(request) as (db, uid):
                return require_chat(db.execute(
                    "DELETE FROM docgems.conversations WHERE user_id=%s AND id=%s RETURNING id",
                    (uid, chat_id)).fetchone())
