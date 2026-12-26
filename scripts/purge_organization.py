"""Offline removal after the 30-day cancellation period. Requires the schema owner."""
import argparse
import os
from pathlib import Path
import shutil
from uuid import UUID

import psycopg


def purge(db, root, org, apply=False):
    key = "org-"+str(UUID(str(org)))
    root = Path(root).absolute()
    folder = root/key
    if root.resolve()!=root or folder.resolve()!=folder:
        raise ValueError("Linked storage is not supported.")
    with db.transaction():
        if not db.execute("""SELECT id FROM docgems.organizations WHERE id=%s
                            AND delete_after<=now() FOR UPDATE""",(org,)).fetchone():
            raise ValueError("Organization missing or retention period still active.")
        if not apply:
            return
        # API must be stopped. Keep access blocked if disk cleanup fails.
        db.execute("DELETE FROM docgems.conversations WHERE workspace=%s OR workspace LIKE %s",(key,key+".%"))
        if db.execute("SELECT 1 WHERE to_regclass('docgems.document_jobs') IS NOT NULL").fetchone():
            db.execute("DELETE FROM docgems.document_jobs WHERE owner=%s", (key,))
        db.execute("DELETE FROM docgems.organizations WHERE id=%s",(org,))
        if folder.exists():
            from rag_training.vector_migrate import purge_owner
            from rag_training.document_storage import purge_replicas
            purge_replicas(folder)
            purge_owner(folder)
            shutil.rmtree(folder)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("org",type=UUID)
    parser.add_argument("--apply-offline",action="store_true")
    args=parser.parse_args()
    from rag_training.server import configure
    configure()
    with psycopg.connect(os.environ["DOCGEMS_MAINTENANCE_DSN"]) as db:
        purge(db,Path(".rag/accounts"),args.org,args.apply_offline)
    print("Removed." if args.apply_offline else "Eligible. Dry run only.")
