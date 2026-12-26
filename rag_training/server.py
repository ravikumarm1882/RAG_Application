"""Validated service entry point. Desktop deployments keep their existing launcher."""
import argparse
import base64
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

SECRETS = ("QDRANT_API_KEY","DATABASE_URL","DOCGEMS_DATABASE_KEYS","DOCGEMS_DOCUMENT_KEYS","SUPABASE_SECRET_KEY",
           "DOCGEMS_SMTP_PASSWORD","RESEND_API_KEY","GROQ_API_KEY","GEMINI_API_KEY","RAG_API_KEY","RAG_USERS","RAG_TENANTS")


def vault_value(ocid):
    import oci
    signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
    client = oci.secrets.SecretsClient(config={}, signer=signer)
    value = client.get_secret_bundle(ocid, stage="CURRENT").data.secret_bundle_content.content
    return base64.b64decode(value, validate=True).decode("utf-8")


def configure():
    if os.getenv("DOCGEMS_PROFILE","development") == "development":
        load_dotenv(Path(".env"), interpolate=False)
    elif Path(".env").exists():
        raise ValueError("Hosted data directories cannot contain .env")
    env = os.environ
    profile = env.get("DOCGEMS_PROFILE","development")
    if profile not in ("development","staging","production"):
        raise ValueError("Invalid DOCGEMS_PROFILE")
    for name in SECRETS:
        file, ocid = env.get(name+"_FILE"), env.get(name+"_OCID")
        if sum(map(bool,(file,ocid,env.get(name)))) > 1:
            raise ValueError("Conflicting sources for "+name)
        if file or ocid:
            try:
                value = Path(file).read_text(encoding="utf8") if file else vault_value(ocid)
                if not value.strip():
                    raise ValueError()
                env[name] = value.rstrip("\r\n")
            except Exception:
                raise ValueError("Unable to read "+name) from None
    env.setdefault("APP_ENV","development" if profile=="development" else "supabase")
    if profile!="development" and env["APP_ENV"]!="supabase":
        raise ValueError("Hosted profiles require Supabase")
    for key, default, low, high in (("DOCGEMS_CACHE_SIZE",128,0,4096),("DOCGEMS_DB_POOL_SIZE",6,0,32),
            ("DOCGEMS_MAX_ORGANIZATIONS",1,1,1000),("DOCGEMS_SMTP_PORT",465,1,65535)):
        value = env.get(key,str(default))
        if not value.isdecimal() or not low<=int(value)<=high:
            raise ValueError("Invalid "+key)
    if env.get("DOCGEMS_SMTP_HOST") and (not env.get("DOCGEMS_SMTP_FROM") or
            bool(env.get("DOCGEMS_SMTP_USER")) != bool(env.get("DOCGEMS_SMTP_PASSWORD"))):
        raise ValueError("Incomplete SMTP configuration")
    for setting in ("DOCGEMS_MONITORING", "DOCGEMS_BACKUPS"):
        if env.get(setting, "false") not in ("true", "false"):
            raise ValueError("Invalid " + setting)
    if env.get("DOCGEMS_ALERT_TO") and not env.get("DOCGEMS_SMTP_HOST"):
        raise ValueError("Configure SMTP before enabling email alerts")
    if not env.get("DOCGEMS_BACKUP_KEEP", "7").isdecimal() or not 1 <= int(env.get("DOCGEMS_BACKUP_KEEP", "7")) <= 365:
        raise ValueError("Invalid backup retention")
    from .document_storage import validate as storage_settings
    storage_settings()
    from .notifications import configured
    configured()
    if env.get("DOCGEMS_JOB_QUEUE", "false") not in ("true", "false"):
        raise ValueError("Invalid queue setting")
    if env.get("DOCGEMS_JOB_QUEUE") == "true" and env.get("APP_ENV", "").strip().lower() == "supabase" and not env.get("DOCGEMS_DOCUMENT_KEYS"):
        raise ValueError("Hosted queue requires document encryption")
    if env.get("DOCGEMS_JOB_QUEUE") == "true":
        from .job_queue import setting
        setting("INDEX_WORKERS", 2, 0 if env.get("APP_ENV") == "supabase" else 1, 16)
        setting("QUEUE_CAPACITY", 32, 1, 500)
        setting("JOB_ATTEMPTS", 4, 1, 12)
    from .vector_cloud import validate
    validate()
    from .api import access_mode
    from .local_ai import privacy_mode
    from .usage import plans
    access_mode()
    privacy_mode()
    plans()
    return profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check",action="store_true")
    parser.add_argument("--probe",action="store_true")
    args = parser.parse_args()
    if args.probe:
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1",8000,timeout=4)
        try:
            headers = {}
            if os.getenv("APP_ENV")=="supabase":
                headers={"Host":urlsplit(os.environ["DOCGEMS_ORIGIN"]).netloc,"X-Forwarded-Proto":"https"}
            conn.request("GET","/health",headers=headers)
            return int(conn.getresponse().status!=200)
        finally:
            conn.close()
    try:
        profile = configure()
    except Exception:
        print("Configuration rejected. Check profile, secret sources, mode and limits.")
        return 1
    hosted = profile != "development"
    if hosted:
        from .cloud_check import report
        checks = report(live=True, profile=profile, vectors=True)
        print(json.dumps(checks),flush=True)
        if not checks["passed"]:
            return 1
    if args.check:
        return 0
    import uvicorn
    uvicorn.run("rag_training.api:create_app",factory=True,host="127.0.0.1",port=8000,workers=1,
                proxy_headers=hosted,forwarded_allow_ips="127.0.0.1",access_log=False,
                timeout_graceful_shutdown=30)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
