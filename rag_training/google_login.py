"""Server-side Google OAuth with Supabase PKCE and opaque DocGems sessions."""
import logging
import os
import re
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from supabase_auth import SyncGoTrueClient, SyncMemoryStorage
from supabase_auth.errors import AuthError

from .session_audit import metadata
from .accounts import Accounts
from .auth import COOKIE, LIFETIME

FLOW = "__Host-docgems-pkce"


class ProfileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    display_name: str = Field(min_length=1, max_length=80)


class RoleEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "admin", "super_admin"]


class StatusEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool = Field(strict=True)


def verified_google(user):
    email = (user.email or "").strip().lower()
    for identity in user.identities or []:
        data = identity.identity_data or {}
        if (user.email_confirmed_at and user.app_metadata.get("provider") == "google"
                and identity.provider == "google" and data.get("email_verified") is True
                and email and str(data.get("email", "")).lower() == email
                and str(identity.user_id) == str(user.id)):
            return UUID(str(user.id)), email
    raise HTTPException(403, "Verified Google identity required.")


class GoogleLogin:
    def __init__(self):
        self.url = os.getenv("SUPABASE_URL", "").rstrip("/")
        self.origin = os.getenv("DOCGEMS_ORIGIN", "").rstrip("/")
        self.key = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
        invited = {s.strip().lower() for s in os.getenv("DOCGEMS_INVITES", "").split(",") if s.strip()}
        if not all(re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?", url)
                   for url in (self.origin, self.url)):
            raise ValueError("Configure HTTPS origins for DOCGEMS_ORIGIN and SUPABASE_URL.")
        dsn = os.getenv("DATABASE_URL")
        if not self.key or not dsn or not invited:
            raise ValueError("Configure SUPABASE_PUBLISHABLE_KEY, DATABASE_URL and DOCGEMS_INVITES.")
        admin = os.getenv("DOCGEMS_BOOTSTRAP_ID")
        days = os.getenv("DEFAULT_CHAT_RETENTION_DAYS", "90").strip()
        if not days.isdecimal() or not 0 <= int(days) <= 3650:
            raise ValueError("DEFAULT_CHAT_RETENTION_DAYS must be an integer from 0 to 3650.")
        self.secret = os.getenv("SUPABASE_SECRET_KEY", "").strip()
        if self.secret and (not self.secret.startswith("sb_secret_") or self.secret == self.key):
            raise ValueError("Use a separate server-only Supabase secret key.")
        self.accounts = Accounts(dsn, invited, UUID(admin) if admin else None, int(days),
                                 self.delete_identity if self.secret else None)

    def delete_identity(self, uid):
        try:
            result = httpx.request("DELETE", f"{self.url}/auth/v1/admin/users/{uid}",
                                   headers={"apikey": self.secret}, json={"should_soft_delete": False},
                                   timeout=8, follow_redirects=False)
            if result.status_code in (200, 204):
                return True
            if result.status_code == 404:
                data = result.json()
                return isinstance(data, dict) and data.get("code") == "user_not_found"
        except (httpx.HTTPError, ValueError):
            pass
        return False

    def client(self, storage):
        return SyncGoTrueClient(url=self.url + "/auth/v1", headers={"apikey": self.key},
                                flow_type="pkce", storage=storage, storage_key="docgems",
                                persist_session=False, auto_refresh_token=False)

    def start(self):
        storage = SyncMemoryStorage()
        client = self.client(storage)
        try:
            url = client.sign_in_with_oauth({"provider": "google", "options": {
                "redirect_to": self.origin + "/auth/callback", "scopes": "openid email profile"
            }}).url
            verifier = storage.get_item("docgems-code-verifier")
            if not verifier:
                raise HTTPException(503, "Could not start sign-in.")
            response = RedirectResponse(url, status_code=303)
            response.set_cookie(FLOW, verifier, max_age=300, secure=True, httponly=True, samesite="lax")
            return response
        finally:
            client.close()

    def exchange(self, code, verifier, device, context):
        client = self.client(SyncMemoryStorage())
        try:
            result = client.exchange_code_for_session({"auth_code": code, "code_verifier": verifier})
            if not result.session or not result.user:
                raise HTTPException(401, "Invalid sign-in.")
            uid, email = verified_google(result.user)
            lifetime = min(LIFETIME, int(result.session.expires_in or 0))
            if lifetime <= 0:
                raise HTTPException(401, "Expired sign-in.")
            return self.accounts.sign_in(uid, email, lifetime, device, context), lifetime
        finally:
            client.close()


def token(request):
    return request.cookies.get(COOKIE, "")


def register_accounts(app, google):
    accounts = google.accounts

    @app.get("/auth/google", include_in_schema=False)
    def start():
        return google.start()

    @app.get("/auth/callback", include_in_schema=False)
    def callback(request: Request, code: str = ""):
        context = metadata(request, accounts.audit_ip)
        verifier = request.cookies.get(FLOW)
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(FLOW, secure=True, httponly=True, samesite="lax")
        try:
            if not verifier or not code or len(code) > 2048:
                raise HTTPException(401, "Restart sign-in.")
            browser = context["browser"]
            platform = context["platform"] if context["platform"] != "Unknown" else "unknown device"
            session, lifetime = google.exchange(code, verifier, f"{browser} on {platform}", context)
            response.set_cookie(COOKIE, session, max_age=lifetime, secure=True,
                                httponly=True, samesite="lax")
        except (AuthError, httpx.HTTPError, ValueError, HTTPException) as exc:
            status = getattr(exc, "status_code", None)
            reason = {403: "access", 409: "deleted", 503: "unavailable"}.get(status, "failed")
            if getattr(exc, "detail", None) != "Account suspended.":
                try:
                    accounts.failed_login("uninvited" if getattr(exc, "detail", None) == "Invitation required."
                                          else reason, context)
                except HTTPException:
                    logging.getLogger(__name__).warning("Failed sign-in audit unavailable")
            response.headers["location"] = "/?signin=" + reason
        return response

    @app.get("/auth/session")
    def session_info(request: Request):
        return accounts.session_info(token(request))

    @app.post("/auth/logout")
    def logout(request: Request, response: Response):
        accounts.logout(token(request), request.headers.get("x-docgems-session"))
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
        return {"signed_in": False}

    @app.get("/auth/me")
    def profile(request: Request):
        return accounts.profile(token(request))

    @app.post("/auth/me")
    def edit(request: Request, change: ProfileEdit):
        return accounts.profile(token(request), change.display_name)

    @app.get("/admin/users")
    def users(request: Request, offset: int = Query(0, ge=0), search: str = Query("", max_length=254)):
        return accounts.report(token(request), offset, search.strip())

    @app.post("/admin/users/{uid}/role")
    def role(request: Request, uid: UUID, change: RoleEdit):
        return accounts.manage(token(request), uid, role=change.role)

    @app.post("/admin/users/{uid}/status")
    def status(request: Request, uid: UUID, change: StatusEdit):
        return accounts.manage(token(request), uid, active=change.active)
