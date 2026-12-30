import os, json, tempfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp())
os.environ["DATABASE_URL"] = "sqlite:///" + (tmp / "db.sqlite").as_posix()
os.environ["JWT_SECRET"] = "test-secret-key-at-least-32-chars-long-nexus!"
os.environ["ENCRYPTION_KEY"] = "test-encryption-key-for-fernet-isolation-1234"
os.environ["SANDBOX_WORK_DIR"] = str(tmp / "sandbox")
os.environ["OPENAI_API_KEY"] = ""; os.environ["ANTHROPIC_API_KEY"] = ""; os.environ["GEMINI_API_KEY"] = ""
(tmp / "sandbox").mkdir()
from core.config import reset_settings_cache
reset_settings_cache()
from storage.database import init_db, session_scope
init_db()
from fastapi.testclient import TestClient
from api.app import create_app
from tests._mission30_test_helpers import register, principal_of, stage_raw_temporary_tool, PASSING_CASES, active_version
from engines.mission30.remediation import TemporaryRemediationService
MISSING = "def greet(params: dict) -> dict:\n    return {'ok': True, 'name': str(params.get('name', ''))}\n"
with TestClient(create_app()) as client:
    admin, data = register(client, "dbg", "admin@example.com")
    p = principal_of(data)
    tool, sub = stage_raw_temporary_tool(client, admin, p, "c4_dbg", source_code=MISSING)
    svc = TemporaryRemediationService()
    with session_scope() as db:
        case = svc.open_case(db, principal=p, tool_id=tool["id"], submission_id=sub["submission_id"])
        d = svc.diagnose_case(db, principal=p, case_id=case["id"], test_cases=PASSING_CASES)
        print("ISSUE", d["issue_code"], "PATCH", json.dumps(d["proposed_patch"], default=str)[:500])
        svc.approve_case(db, principal=p, case_id=case["id"])
        res = svc.verify_case(db, principal=p, case_id=case["id"], test_cases=PASSING_CASES)
        print("STATUS", res["status"], "ERR", res.get("error_message"))
        print("VRES", json.dumps(res.get("verification_result"), default=str)[:1000])
        from storage.models import VerificationRun, ToolVersion
        if res.get("verification_run_id"):
            run = db.get(VerificationRun, res["verification_run_id"])
            print("REPORT", json.dumps(run.report, default=str)[:5000])
        print("VERSIONS", [(v.version, v.is_active, v.source_code) for v in db.query(ToolVersion).filter_by(tool_id=tool["id"]).all()])
