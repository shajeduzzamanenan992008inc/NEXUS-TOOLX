import os, json, tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = "sqlite:///" + (tmp / "db.sqlite").as_posix()
os.environ["JWT_SECRET"] = "test-secret-key-at-least-32-chars-long-nexus!"
os.environ["ENCRYPTION_KEY"] = "test-encryption-key-for-fernet-isolation-1234"
os.environ["SANDBOX_WORK_DIR"] = str(tmp / "sandbox")
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
(tmp / "sandbox").mkdir()
from core.config import reset_settings_cache
reset_settings_cache()
from storage.database import init_db, session_scope
init_db()
from fastapi.testclient import TestClient
from api.app import create_app
from tests._mission30_test_helpers import register, principal_of, default_source, PASSING_CASES
from engines.mission30.ingestion import StagedIngestionService
with TestClient(create_app()) as client:
    admin, data = register(client, "dbg", "admin@example.com")
    p = principal_of(data)
    svc = StagedIngestionService()
    cand = {"namespace":"mission30.recovery","name":"f2_duplicate_delivery","description":"d","category":"productivity","version":"1.0.0","source_code":default_source()}
    with session_scope() as db:
        job = svc.create_job(db, principal=p, source_type="imported", source_identity="archive://x", candidate=cand, test_cases=PASSING_CASES, idempotency_key="dbg1", policy={"run_benchmark": False})
        out = svc.process_job(db, principal=p, job_id=job["id"])
        print("STATUS", out["status"], "ERR", out.get("error_message"))
        print("CHECKPOINT", json.dumps(out.get("checkpoint"), default=str)[:3000])
        if out.get("verification_run_id"):
            from storage.models import VerificationRun
            run = db.get(VerificationRun, out["verification_run_id"])
            print("REPORT", json.dumps(run.report, default=str)[:4000])
