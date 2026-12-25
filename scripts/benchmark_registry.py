"""Phase 19 — 10,000+ Tool Registry Metadata Scale & Latency Benchmark.

IMPORTANT:
Every seeded record is strictly flagged `is_benchmark=True` and
`source='benchmark_metadata'` so it is NEVER confused with real functional tools
and is excluded from default discovery and execution!
"""

from __future__ import annotations

import hashlib
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import sessionmaker

from core.types import TOOL_CATEGORIES, Principal, RegistryScope, ToolSource, TrustStatus, UserRole
from engines.tool_discovery.engine import UniversalToolDiscoveryEngine
from storage.database import create_db_engine
from storage.models import Base, Tenant, ToolRegistryRecord


def run_benchmark(count: int = 10_500, cleanup: bool = True) -> dict[str, Any]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="nexus_bench_"))
    db_file = tmp_dir / "bench_registry.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    discovery = UniversalToolDiscoveryEngine()

    with SessionLocal() as db:
        tenant = Tenant(slug="benchmark", name="Benchmark Tenant")
        db.add(tenant)
        db.flush()
        principal = Principal(
            actor_id="bench-runner",
            actor_type="system",
            tenant_id=tenant.id,
            role=UserRole.ADMIN,
            scopes=["*"],
        )

        # 1. Bulk insert benchmark metadata rows in chunks of 1,000
        t0 = time.perf_counter()
        batch_size = 1000
        inserted = 0
        while inserted < count:
            chunk_n = min(batch_size, count - inserted)
            rows = []
            for i in range(inserted, inserted + chunk_n):
                cat = TOOL_CATEGORIES[i % len(TOOL_CATEGORIES)]
                ns = f"bench.{cat}"
                name = f"meta_tool_{i:05d}"
                desc = f"Benchmark metadata entry {i} for category {cat} testing search and pagination performance."
                rows.append(
                    {
                        "id": str(uuid.uuid4()),
                        "tenant_id": tenant.id,
                        "registry_scope": RegistryScope.PROJECT.value,
                        "namespace": ns,
                        "name": name,
                        "description": desc,
                        "category": cat,
                        "source": ToolSource.BENCHMARK_METADATA.value,
                        "creator": "benchmark-script",
                        "version": "0.1.0-bench",
                        "trust_status": TrustStatus.UNTRUSTED.value,
                        "security_status": "not_executable",
                        "test_status": "not_run",
                        "is_revoked": False,
                        "is_benchmark": True,
                        "input_schema": {"type": "object", "properties": {}},
                        "output_schema": {"type": "object"},
                        "compatibility": {"benchmark_only": True},
                        "tags": ["benchmark", cat],
                        "usage_count": i % 50,
                        "error_count": 0,
                        "avg_latency_ms": 0.0,
                        "dedup_hash": hashlib.sha256(f"{ns}:{name}".encode()).hexdigest(),
                    }
                )
            db.execute(ToolRegistryRecord.__table__.insert(), rows)
            db.commit()
            inserted += chunk_n
        insert_ms = (time.perf_counter() - t0) * 1000.0

        total_rows = int(db.scalar(select(func.count(ToolRegistryRecord.id))) or 0)

        # 2. Pagination query timing
        t1 = time.perf_counter()
        page_res = discovery.search(db, principal=principal, include_benchmark=True, page=10, page_size=50)
        page_ms = (time.perf_counter() - t1) * 1000.0

        # 3. Category filter query timing
        t2 = time.perf_counter()
        cat_res = discovery.search(db, principal=principal, category="databases", include_benchmark=True, page=1, page_size=50)
        cat_ms = (time.perf_counter() - t2) * 1000.0

        # 4. Keyword search timing
        t3 = time.perf_counter()
        kw_res = discovery.search(db, principal=principal, query="meta_tool_08420", include_benchmark=True, page=1, page_size=25)
        kw_ms = (time.perf_counter() - t3) * 1000.0

        # 5. Category aggregation timing
        t4 = time.perf_counter()
        cats = discovery.category_summary(db, principal=principal, include_benchmark=True)
        agg_ms = (time.perf_counter() - t4) * 1000.0

        if cleanup:
            db.execute(delete(ToolRegistryRecord).where(ToolRegistryRecord.is_benchmark.is_(True)))
            db.commit()

    engine.dispose()
    db_size_mb = round(db_file.stat().st_size / (1024 * 1024), 2) if db_file.exists() else 0.0
    if cleanup:
        try:
            db_file.unlink(missing_ok=True)
            tmp_dir.rmdir()
        except OSError:
            pass

    return {
        "note": "All benchmark rows are flagged is_benchmark=True / source=benchmark_metadata (never fake functional tools).",
        "target_count": count,
        "inserted_count": total_rows,
        "insert_total_ms": round(insert_ms, 2),
        "insert_rate_rows_per_sec": round(total_rows / max(insert_ms / 1000.0, 0.001), 1),
        "pagination_query_ms": round(page_ms, 2),
        "pagination_returned": len(page_res["items"]),
        "category_filter_ms": round(cat_ms, 2),
        "category_filter_total": cat_res["total"],
        "keyword_search_ms": round(kw_ms, 2),
        "keyword_matches": kw_res["total"],
        "category_aggregation_ms": round(agg_ms, 2),
        "categories_covered": sum(1 for c in cats if c["count"] > 0),
        "sqlite_db_size_mb": db_size_mb,
    }


if __name__ == "__main__":
    import json

    print(json.dumps(run_benchmark(), indent=2))
