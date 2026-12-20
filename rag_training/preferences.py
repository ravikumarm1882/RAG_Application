"""Account defaults for private AI. Never change a shared pipeline or environment."""
from copy import copy
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .answer_modes import AnswerMode


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    answer_mode: AnswerMode = "balanced"
    search: Literal["auto", "hybrid", "dense", "bm25"] = "auto"
    length: Literal["auto", "short", "detailed"] = "auto"
    tone: Literal["auto", "professional", "simple", "technical"] = "auto"
    language: Literal["auto", "English", "Hindi", "Telugu"] = "auto"
    format: Literal["auto", "bullets", "paragraphs"] = "auto"
    instructions: str = Field(default="", max_length=1000)
    sources: Literal["expanded", "collapsed"] = "expanded"
    text_size: Literal["standard", "large", "extra-large"] = "standard"
    reading: Literal["light", "dark", "system"] = "light"
    temporary: bool = False


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=0, le=2**63 - 2)


class Save(Revision):
    preferences: Preferences


def read(db, uid, crypto):
    row = db.execute("SELECT settings,protected,version FROM docgems.user_preferences "
                     "WHERE user_id=%s", (uid,)).fetchone()
    if not row:
        return Preferences(), 0
    crypto.reveal("user_preferences", uid, uid, row)
    return Preferences.model_validate_json(row["settings"]), row["version"]


def register(privacy):
    crypto = privacy.accounts.crypto

    def response(settings, version):
        return dict(preferences=settings, version=version, instructions_enabled=bool(crypto.ring))

    @privacy.app.get("/v1/preferences")
    def get(request: Request):
        with privacy.scope(request) as (db, uid, _):
            return response(*read(db, uid, crypto))

    def update(request, expected, settings):
        # scope locks the profile, serializing first writes, updates and deletion.
        with privacy.scope(request) as (db, uid, _):
            _, version = read(db, uid, crypto)
            if expected != version:
                raise HTTPException(409, "Preferences changed. Reload before saving.")
            if settings.instructions and not crypto.ring:
                raise HTTPException(422, "Personal instructions require database encryption.")
            fields = crypto.protect("user_preferences", uid, uid, {"settings": settings.model_dump_json()})
            db.execute("INSERT INTO docgems.user_preferences(user_id,settings,protected,version) "
                       "VALUES (%s,%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET "
                       "settings=excluded.settings,protected=excluded.protected,"
                       "version=excluded.version,updated_at=now()",
                       (uid, fields["settings"], fields["protected"], version + 1))
            return response(settings, version + 1)

    @privacy.app.post("/v1/preferences")
    def save(request: Request, change: Save):
        return update(request, change.version, change.preferences)

    @privacy.app.post("/v1/preferences/reset")
    def reset(request: Request, change: Revision):
        return update(request, change.version, Preferences())


def resolve(pipeline, settings):
    """Keep workspace configuration intact. Preferences are presentation hints only."""
    if pipeline.privacy != "private":
        return pipeline
    hints = []
    for key in ("length", "tone", "format", "language"):
        value = getattr(settings, key)
        if value != "auto":
            hints.append(f"Answer {key}: {value}.")
    if settings.instructions:
        hints.append(settings.instructions)
    if not hints:
        return pipeline
    local = copy(pipeline)
    local.instructions = "\n".join(filter(None, [pipeline.instructions, *hints,
        "Keep all evidence quotes verbatim in the source language."]))
    return local
