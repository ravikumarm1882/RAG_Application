"""Account defaults for private AI. Never change a shared pipeline or environment."""
from copy import copy
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .answer_modes import AnswerMode


TEMPLATES = {
    "briefing": "Start with the main finding and retain material conditions.",
    "study": "Explain terminology and organize the facts for study.",
    "review": "Highlight document requirements, deadlines and exceptions.",
}


class Presentation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    length: Literal["auto", "short", "medium", "detailed", "comprehensive"] = "auto"
    tone: Literal["auto", "professional", "simple", "technical", "friendly", "academic"] = "auto"
    language: Literal["auto", "English", "Hindi", "Telugu"] = "auto"
    format: Literal["auto", "bullets", "paragraphs", "table", "steps"] = "auto"
    audience: Literal["auto", "beginner", "intermediate", "expert"] = "auto"
    template: Literal["auto", "briefing", "study", "review"] = "auto"
    section: Literal["auto", "summary", "findings", "recommendations"] = "auto"


class Appearance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    theme: Literal["system", "light", "dark"] = "system"
    scale: Literal["standard", "large", "extra-large"] = "standard"
    contrast: Literal["system", "high"] = "system"
    motion: Literal["system", "reduced"] = "system"
    layout: Literal["comfortable", "compact", "wide"] = "comfortable"
    shortcuts: bool = True


class WorkspaceDefaults(Presentation):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    answer_mode: AnswerMode = "balanced"
    search: Literal["auto", "hybrid", "dense", "bm25"] = "auto"


class Preferences(WorkspaceDefaults):
    instructions: str = Field(default="", max_length=1000)
    sources: Literal["expanded", "collapsed"] = "expanded"
    text_size: Literal["standard", "large", "extra-large"] = "standard"
    reading: Literal["inherit", "light", "dark", "system"] = "inherit"
    appearance: Appearance = Field(default_factory=Appearance)
    temporary: bool = False


class StoredPreferences(Preferences):
    # Keep sparse dictionaries through JSON round trips, including explicit "auto".
    workspaces: dict[str, dict[str, str]] = Field(default_factory=dict)


def effective(settings, key):
    overrides = getattr(settings, "workspaces", {}).get(key, {})
    values = WorkspaceDefaults.model_validate(overrides).model_dump(exclude_unset=True)
    return settings.model_copy(update=values)


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=0, le=2**63 - 2)


class Save(Revision):
    preferences: Preferences


class AppearanceChange(Revision):
    appearance: Appearance


class WorkspaceChange(Revision):
    overrides: WorkspaceDefaults


def read(db, uid, crypto):
    row = db.execute("SELECT settings,protected,version FROM docgems.user_preferences "
                     "WHERE user_id=%s", (uid,)).fetchone()
    if not row:
        return StoredPreferences(), 0
    crypto.reveal("user_preferences", uid, uid, row)
    return StoredPreferences.model_validate_json(row["settings"]), row["version"]


def register(privacy, root):
    from . import workspaces

    crypto = privacy.accounts.crypto

    def selected(request, uid, db):
        key = workspaces.selected(request)
        owner = root / str(uid)
        if owner.resolve() != root.resolve() / str(uid):
            raise HTTPException(503, "Workspace storage unavailable.")
        if key.startswith("org-"):
            from uuid import UUID
            from .organizations import require
            require(db, uid, UUID(key[4:]))
        elif key != "default":
            workspaces.settings(owner, key)
        return key

    def response(key, settings, version):
        return dict(preferences=settings.model_dump(exclude={"workspaces"}),
                    workspace=key, overrides=settings.workspaces.get(key, {}),
                    version=version, instructions_enabled=bool(crypto.ring))

    @privacy.app.get("/v1/preferences")
    def get(request: Request):
        with privacy.scope(request) as (db, uid, _):
            return response(selected(request, uid, db), *read(db, uid, crypto))

    def update(request, expected, settings):
        # scope locks the profile, serializing first writes, updates and deletion.
        with privacy.scope(request) as (db, uid, _):
            key = selected(request, uid, db)
            current, version = read(db, uid, crypto)
            if expected != version:
                raise HTTPException(409, "Preferences changed. Reload before saving.")
            if isinstance(settings, Appearance):
                settings = current.model_copy(update={"appearance": settings})
            elif isinstance(settings, WorkspaceChange):
                changes = settings.overrides.model_dump(exclude_unset=True)
                if changes:
                    current.workspaces[key] = changes
                else:
                    current.workspaces.pop(key, None)
                settings = current
            else:
                settings = StoredPreferences(**settings.model_dump(), workspaces=current.workspaces)
            if settings.instructions and not crypto.ring:
                raise HTTPException(422, "Personal instructions require database encryption.")
            fields = crypto.protect("user_preferences", uid, uid, {"settings": settings.model_dump_json()})
            db.execute("INSERT INTO docgems.user_preferences(user_id,settings,protected,version) "
                       "VALUES (%s,%s,%s,%s) ON CONFLICT (user_id) DO UPDATE SET "
                       "settings=excluded.settings,protected=excluded.protected,"
                       "version=excluded.version,updated_at=now()",
                       (uid, fields["settings"], fields["protected"], version + 1))
            return response(key, settings, version + 1)

    @privacy.app.post("/v1/preferences/workspace")
    def workspace(request: Request, change: WorkspaceChange):
        if not request.headers.get("x-docgems-workspace"):
            raise HTTPException(422, "Select a workspace.")
        return update(request, change.version, change)

    @privacy.app.post("/v1/preferences")
    def save(request: Request, change: Save):
        return update(request, change.version, change.preferences)

    @privacy.app.post("/v1/preferences/reset")
    def reset(request: Request, change: Revision):
        return update(request, change.version, Preferences())

    @privacy.app.post("/v1/preferences/appearance")
    def appearance(request: Request, change: AppearanceChange):
        result = update(request, change.version, change.appearance)
        return dict(appearance=result["preferences"]["appearance"], version=result["version"])


def resolve(pipeline, settings):
    """Keep workspace configuration intact. Preferences are presentation hints only."""
    if pipeline.privacy != "private":
        return pipeline
    hints = []
    for key in ("length", "tone", "language", "audience", "section"):
        value = getattr(settings, key)
        if value != "auto":
            hints.append(f"Answer {key}: {value}.")
    if settings.template != "auto":
        hints.append(TEMPLATES[settings.template])
    if settings.format != "auto":
        hints.append(f"Answer format: {settings.format}. Write one plain claim per item. The app formats the items.")
    if settings.section == "recommendations":
        hints.append("Include only recommendations explicitly made in the evidence.")
    if settings.instructions:
        hints.append(settings.instructions)
    if not hints:
        return pipeline
    local = copy(pipeline)
    local.instructions = "\n".join(filter(None, [pipeline.instructions, *hints,
        "Keep all evidence quotes verbatim in the source language."]))
    return local
