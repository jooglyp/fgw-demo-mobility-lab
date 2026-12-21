"""Durable state: the ingested demand table, artifacts, runs, jobs, approvals, promotions and the audit trail.

The same code runs on SQLite (single process demo and tests) and on Postgres
(the compose stack, where the API and the batch worker are separate processes).
Timestamps are ISO-8601 UTC strings and JSON is text, so both backends behave
the same way.

The audit trail holds identifiers, versions, counts and reason codes. It never
holds question text or prompts. Of a model's output it holds the intent and the
band of a draft, which are values of a fixed list, and a route id only when it
is one of the network's.
"""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import sqlalchemy as sa
from sqlalchemy import event as sa_event
from sqlalchemy.exc import IntegrityError

from .data import Demand
from .errors import ExecutionRefused, NotFound

metadata = sa.MetaData()

kv = sa.Table(
    "kv",
    metadata,
    sa.Column("key", sa.String(60), primary_key=True),
    sa.Column("value", sa.Text, nullable=False),
)

datasets = sa.Table(
    "datasets",
    metadata,
    sa.Column("dataset_sha", sa.String(64), primary_key=True),
    sa.Column("start_day", sa.String(10), nullable=False),
    sa.Column("days", sa.Integer, nullable=False),
    sa.Column("row_count", sa.Integer, nullable=False),
    sa.Column("ingested_at", sa.String(40), nullable=False),
)

demand = sa.Table(
    "demand_hourly",
    metadata,
    sa.Column("dataset_sha", sa.String(64), primary_key=True),
    sa.Column("day", sa.String(10), primary_key=True),
    sa.Column("route_id", sa.String(12), primary_key=True),
    sa.Column("hour", sa.Integer, primary_key=True),
    sa.Column("weekday", sa.Integer, nullable=False),  # 0 is Monday
    sa.Column("boardings", sa.Integer, nullable=False),
)

artifacts = sa.Table(
    "artifacts",
    metadata,
    sa.Column("artifact_id", sa.String(80), primary_key=True),
    sa.Column("kind", sa.String(24), nullable=False),  # model, benchmark, features
    sa.Column("content", sa.Text, nullable=False),
    sa.Column("run_id", sa.String(40)),
    sa.Column("created_at", sa.String(40), nullable=False),
)

runs = sa.Table(
    "runs",
    metadata,
    sa.Column("run_id", sa.String(40), primary_key=True),
    sa.Column("kind", sa.String(16), nullable=False),  # pipeline or question
    sa.Column("status", sa.String(24), nullable=False),
    sa.Column("requested_by", sa.String(60), nullable=False),
    sa.Column("state", sa.Text, nullable=False, default="{}"),
    sa.Column("outcome", sa.Text, nullable=False, default="{}"),
    sa.Column("traceparent", sa.String(80)),
    sa.Column("trace_id", sa.String(40)),
    sa.Column("created_at", sa.String(40), nullable=False),
    sa.Column("updated_at", sa.String(40), nullable=False),
)

jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("job_id", sa.String(40), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("kind", sa.String(16), nullable=False),
    sa.Column("payload", sa.Text, nullable=False, default="{}"),
    sa.Column("state", sa.String(16), nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False, default=0),
    sa.Column("leased_by", sa.String(60)),
    sa.Column("lease_until", sa.String(40)),
    sa.Column("last_error", sa.String(120)),
    sa.Column("created_at", sa.String(40), nullable=False),
)

approvals = sa.Table(
    "approvals",
    metadata,
    sa.Column("approval_id", sa.String(40), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("artifact_version", sa.String(40), nullable=False),
    sa.Column("reviewer", sa.String(60), nullable=False),
    sa.Column("action", sa.String(12), nullable=False),
    sa.Column("state", sa.String(16), nullable=False),  # active or consumed
    sa.Column("expires_at", sa.String(40), nullable=False),
    sa.Column("created_at", sa.String(40), nullable=False),
)

promotions = sa.Table(
    "promotions",
    metadata,
    sa.Column("effect_key", sa.String(100), primary_key=True),
    sa.Column("run_id", sa.String(40), nullable=False),
    sa.Column("approval_id", sa.String(40), nullable=False),
    sa.Column("artifact_version", sa.String(40), nullable=False),
    sa.Column("previous_version", sa.String(40)),
    sa.Column("promoted_at", sa.String(40), nullable=False),
)

audit = sa.Table(
    "audit",
    metadata,
    sa.Column("seq", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("ts", sa.String(40), nullable=False),
    sa.Column("run_id", sa.String(40)),
    sa.Column("trace_id", sa.String(40)),
    sa.Column("actor", sa.String(60), nullable=False),
    sa.Column("event", sa.String(40), nullable=False),
    sa.Column("detail", sa.Text, nullable=False, default="{}"),
)

CHAMPION_KEY = "champion"


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _iso(value: datetime) -> str:
    return value.isoformat()


def make_engine(database_url: str) -> sa.Engine:
    if database_url.startswith("sqlite"):
        engine = sa.create_engine(
            database_url, connect_args={"check_same_thread": False, "timeout": 15}
        )

        @sa_event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn: Any, _record: Any) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=15000")
            cur.close()

        return engine
    return sa.create_engine(database_url, pool_pre_ping=True)


class Store:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine = make_engine(database_url)

    # -- lifecycle -----------------------------------------------------------------
    def create_all(self) -> None:
        metadata.create_all(self.engine)

    def ping(self) -> bool:
        with self.engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
        return True

    def close(self) -> None:
        self.engine.dispose()

    def shared_value(self, key: str, default: str) -> str:
        """Return the stored value for ``key``, storing ``default`` first if there is none."""
        try:
            with self.engine.begin() as conn:
                conn.execute(kv.insert().values(key=key, value=default))
        except IntegrityError:
            pass
        with self.engine.connect() as conn:
            return str(conn.execute(sa.select(kv.c.value).where(kv.c.key == key)).scalar_one())

    # -- demand table --------------------------------------------------------------
    def ingest(self, table: Demand, now: datetime) -> bool:
        """Store a validated demand table. Returns False when this exact table is already stored."""
        with self.engine.connect() as conn:
            known = conn.execute(
                sa.select(datasets.c.dataset_sha).where(datasets.c.dataset_sha == table.sha256)
            ).first()
        if known:
            return False
        rows = []
        for r, route_id in enumerate(table.routes):
            for d in range(table.days):
                day = table.day(d)
                for h in range(table.values.shape[2]):
                    rows.append(
                        {
                            "dataset_sha": table.sha256,
                            "day": day.isoformat(),
                            "route_id": route_id,
                            "hour": 6 + h,
                            "weekday": day.weekday(),
                            "boardings": int(table.values[r, d, h]),
                        }
                    )
        try:
            with self.engine.begin() as conn:
                conn.execute(
                    datasets.insert().values(
                        dataset_sha=table.sha256,
                        start_day=table.start.isoformat(),
                        days=table.days,
                        row_count=len(rows),
                        ingested_at=_iso(now),
                    )
                )
                for start in range(0, len(rows), 5000):
                    conn.execute(demand.insert(), rows[start : start + 5000])
        except IntegrityError:
            return False  # another process stored the same table first
        return True

    def latest_dataset(self) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                datasets.select().order_by(datasets.c.ingested_at.desc(), datasets.c.dataset_sha)
            ).first()
        return dict(row._mapping) if row else None

    def load_demand(self, dataset_sha: str, route_ids: tuple[str, ...], hours: int) -> Demand:
        with self.engine.connect() as conn:
            info = conn.execute(
                datasets.select().where(datasets.c.dataset_sha == dataset_sha)
            ).first()
            if info is None:
                raise NotFound(code="DATASET_NOT_FOUND")
            rows = conn.execute(
                sa.select(demand.c.day, demand.c.route_id, demand.c.hour, demand.c.boardings).where(
                    demand.c.dataset_sha == dataset_sha
                )
            ).all()
        start = date.fromisoformat(info.start_day)
        index = {r: i for i, r in enumerate(route_ids)}
        values = np.zeros((len(route_ids), info.days, hours), dtype=np.int64)
        for day, route_id, hour, boardings in rows:
            values[index[route_id], (date.fromisoformat(day) - start).days, hour - 6] = boardings
        return Demand(route_ids, start, values, dataset_sha)

    # Allowlisted queries. Every value below is a bound parameter; no SQL text comes from a
    # request or from a model.
    def history_total(
        self,
        dataset_sha: str,
        route_id: str,
        first_day: date,
        last_day: date,
        weekdays: tuple[int, ...],
        first_hour: int,
        last_hour: int,
    ) -> int:
        stmt = sa.select(sa.func.coalesce(sa.func.sum(demand.c.boardings), 0)).where(
            demand.c.dataset_sha == dataset_sha,
            demand.c.route_id == route_id,
            demand.c.day >= first_day.isoformat(),
            demand.c.day <= last_day.isoformat(),
            demand.c.weekday.in_(weekdays),
            demand.c.hour >= first_hour,
            demand.c.hour < last_hour,
        )
        with self.engine.connect() as conn:
            return int(conn.execute(stmt).scalar() or 0)

    def hourly_means(
        self,
        dataset_sha: str,
        route_id: str,
        first_day: date,
        last_day: date,
        weekdays: tuple[int, ...],
        first_hour: int,
        last_hour: int,
    ) -> list[tuple[int, float]]:
        """Mean boardings per start hour, as (hour, mean) in hour order."""
        stmt = (
            sa.select(demand.c.hour, sa.func.sum(demand.c.boardings), sa.func.count())
            .where(
                demand.c.dataset_sha == dataset_sha,
                demand.c.route_id == route_id,
                demand.c.day >= first_day.isoformat(),
                demand.c.day <= last_day.isoformat(),
                demand.c.weekday.in_(weekdays),
                demand.c.hour >= first_hour,
                demand.c.hour < last_hour,
            )
            .group_by(demand.c.hour)
            .order_by(demand.c.hour)
        )
        with self.engine.connect() as conn:
            return [(int(h), float(total) / int(n)) for h, total, n in conn.execute(stmt).all()]

    # -- artifacts -----------------------------------------------------------------
    def put_artifact(
        self,
        artifact_id: str,
        kind: str,
        content: dict[str, Any],
        now: datetime,
        run_id: str | None,
    ) -> None:
        """Store an artifact under its id. Storing the same id again is a no-op."""
        try:
            with self.engine.begin() as conn:
                conn.execute(
                    artifacts.insert().values(
                        artifact_id=artifact_id,
                        kind=kind,
                        content=json.dumps(content, sort_keys=True),
                        run_id=run_id,
                        created_at=_iso(now),
                    )
                )
        except IntegrityError:
            pass

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(
                sa.select(artifacts.c.content).where(artifacts.c.artifact_id == artifact_id)
            ).first()
        if row is None:
            raise NotFound(code="ARTIFACT_NOT_FOUND")
        return json.loads(row.content)

    def champion(self) -> dict[str, Any] | None:
        """The promoted model: {"version", "run_id", "promoted_at"} or None."""
        with self.engine.connect() as conn:
            row = conn.execute(sa.select(kv.c.value).where(kv.c.key == CHAMPION_KEY)).first()
        return json.loads(row.value) if row else None

    # -- runs ----------------------------------------------------------------------
    def create_run(
        self,
        kind: str,
        requested_by: str,
        now: datetime,
        *,
        traceparent: str | None,
        trace_id: str | None,
        state: dict[str, Any] | None = None,
        status: str = "queued",
    ) -> str:
        run_id = new_id("run")
        with self.engine.begin() as conn:
            conn.execute(
                runs.insert().values(
                    run_id=run_id,
                    kind=kind,
                    status=status,
                    requested_by=requested_by,
                    state=json.dumps(state or {}, sort_keys=True),
                    outcome="{}",
                    traceparent=traceparent,
                    trace_id=trace_id,
                    created_at=_iso(now),
                    updated_at=_iso(now),
                )
            )
        return run_id

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(runs.select().where(runs.c.run_id == run_id)).first()
        if row is None:
            raise NotFound(code="RUN_NOT_FOUND")
        out = dict(row._mapping)
        out["state"] = json.loads(out["state"])
        out["outcome"] = json.loads(out["outcome"])
        return out

    def list_runs(self, kind: str, limit: int = 50) -> list[dict[str, Any]]:
        stmt = (
            sa.select(runs.c.run_id, runs.c.status, runs.c.requested_by, runs.c.created_at)
            .where(runs.c.kind == kind)
            .order_by(runs.c.created_at.desc())
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(stmt).all()]

    def update_run(
        self,
        run_id: str,
        now: datetime,
        *,
        status: str | None = None,
        state: dict[str, Any] | None = None,
        outcome: dict[str, Any] | None = None,
        expect_status: str | None = None,
    ) -> bool:
        """Write to a run. With ``expect_status`` the write happens only while the run still
        has that status, and the return value says whether it happened."""
        values: dict[str, Any] = {"updated_at": _iso(now)}
        if status is not None:
            values["status"] = status
        if state is not None:
            values["state"] = json.dumps(state, sort_keys=True)
        if outcome is not None:
            values["outcome"] = json.dumps(outcome, sort_keys=True)
        stmt = runs.update().where(runs.c.run_id == run_id)
        if expect_status is not None:
            stmt = stmt.where(runs.c.status == expect_status)
        with self.engine.begin() as conn:
            return conn.execute(stmt.values(**values)).rowcount == 1

    # -- jobs ----------------------------------------------------------------------
    def enqueue(self, run_id: str, kind: str, payload: dict[str, Any], now: datetime) -> str:
        job_id = new_id("job")
        with self.engine.begin() as conn:
            conn.execute(
                jobs.insert().values(
                    job_id=job_id,
                    run_id=run_id,
                    kind=kind,
                    payload=json.dumps(payload),
                    state="queued",
                    attempts=0,
                    created_at=_iso(now),
                )
            )
        return job_id

    def lease_job(
        self,
        worker_id: str,
        now: datetime,
        lease_seconds: int = 120,
        kinds: tuple[str, ...] | None = None,
    ) -> dict[str, Any] | None:
        """Take one runnable job. A job whose lease ran out is runnable again.

        The conditional update makes the claim safe when several workers poll. ``kinds``
        limits the claim to those job kinds.
        """
        now_iso = _iso(now)
        runnable = sa.or_(
            jobs.c.state == "queued",
            sa.and_(jobs.c.state == "leased", jobs.c.lease_until < now_iso),
        )
        if kinds is not None:
            runnable = sa.and_(runnable, jobs.c.kind.in_(kinds))
        with self.engine.begin() as conn:
            candidates = conn.execute(
                sa.select(jobs.c.job_id, jobs.c.state, jobs.c.lease_until)
                .where(runnable)
                .order_by(jobs.c.created_at)
                .limit(5)
            ).all()
            for cand in candidates:
                claimed = conn.execute(
                    jobs.update()
                    .where(
                        jobs.c.job_id == cand.job_id,
                        jobs.c.state == cand.state,
                        sa.or_(
                            jobs.c.lease_until == cand.lease_until, jobs.c.lease_until.is_(None)
                        ),
                    )
                    .values(
                        state="leased",
                        leased_by=worker_id,
                        lease_until=_iso(now + timedelta(seconds=lease_seconds)),
                        attempts=jobs.c.attempts + 1,
                    )
                )
                if claimed.rowcount == 1:
                    row = conn.execute(jobs.select().where(jobs.c.job_id == cand.job_id)).first()
                    assert row is not None
                    return {
                        "job_id": row.job_id,
                        "run_id": row.run_id,
                        "kind": row.kind,
                        "payload": json.loads(row.payload),
                        "attempts": row.attempts,
                    }
        return None

    def finish_job(self, job_id: str, state: str, error_code: str | None = None) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                jobs.update()
                .where(jobs.c.job_id == job_id)
                .values(state=state, last_error=error_code, lease_until=None)
            )

    def requeue_job(self, job_id: str, error_code: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                jobs.update()
                .where(jobs.c.job_id == job_id)
                .values(state="queued", last_error=error_code, lease_until=None)
            )

    def job_counts(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                sa.select(jobs.c.state, sa.func.count()).group_by(jobs.c.state)
            ).all()
        return {state: int(count) for state, count in rows}

    # -- approvals and promotions --------------------------------------------------
    def save_approval(self, row: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            conn.execute(approvals.insert().values(**row))

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        with self.engine.connect() as conn:
            row = conn.execute(
                approvals.select().where(approvals.c.approval_id == approval_id)
            ).first()
        if row is None:
            raise NotFound(code="APPROVAL_NOT_FOUND")
        return dict(row._mapping)

    def approvals_for_run(self, run_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                approvals.select()
                .where(approvals.c.run_id == run_id)
                .order_by(approvals.c.created_at)
            ).all()
        return [dict(r._mapping) for r in rows]

    def get_promotion(self, effect_key: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                promotions.select().where(promotions.c.effect_key == effect_key)
            ).first()
        return dict(row._mapping) if row else None

    def count_promotions(self) -> int:
        with self.engine.connect() as conn:
            return int(
                conn.execute(sa.select(sa.func.count()).select_from(promotions)).scalar() or 0
            )

    def promote(
        self,
        *,
        effect_key: str,
        run_id: str,
        approval_id: str,
        artifact_version: str,
        expected_previous: str | None,
        now: datetime,
    ) -> dict[str, Any]:
        """Make one artifact the serving model, exactly once.

        The promotion row, the champion pointer and the consumed approval are written in
        one transaction. The effect key is unique, so a replay or a concurrent duplicate
        cannot promote twice. The promotion is refused when the champion is no longer the
        one the run was evaluated against, or when the run is no longer waiting for it.

        Two executors that promote two different approved runs at the same moment both read
        the same champion. The swap is therefore conditional on the value that was read, and
        the run's status changes in the same transaction: the second one finds the pointer
        changed, writes nothing and is refused.
        """
        existing = self.get_promotion(effect_key)
        if existing is not None:
            return {**existing, "duplicate": True}
        duplicate = False
        try:
            with self.engine.begin() as conn:
                # Looked up again inside the transaction: another executor may have recorded
                # this promotion since the lookup above. That is a replay, not a changed champion.
                seen = conn.execute(
                    sa.select(promotions.c.effect_key).where(promotions.c.effect_key == effect_key)
                ).first()
                duplicate = seen is not None
                if not duplicate:
                    row = conn.execute(
                        sa.select(kv.c.value).where(kv.c.key == CHAMPION_KEY).with_for_update()
                    ).first()
                    current = json.loads(row.value)["version"] if row else None
                    if current != expected_previous:
                        raise ExecutionRefused(code="CHAMPION_CHANGED")
                    waiting = conn.execute(
                        runs.update()
                        .where(runs.c.run_id == run_id, runs.c.status == "awaiting_approval")
                        .values(status="promoted", updated_at=_iso(now))
                    )
                    if waiting.rowcount != 1:
                        raise ExecutionRefused(code="RUN_NOT_AWAITING_APPROVAL")
                    conn.execute(
                        promotions.insert().values(
                            effect_key=effect_key,
                            run_id=run_id,
                            approval_id=approval_id,
                            artifact_version=artifact_version,
                            previous_version=current,
                            promoted_at=_iso(now),
                        )
                    )
                    pointer = json.dumps(
                        {"version": artifact_version, "run_id": run_id, "promoted_at": _iso(now)}
                    )
                    if row:
                        swapped = conn.execute(
                            kv.update()
                            .where(kv.c.key == CHAMPION_KEY, kv.c.value == row.value)
                            .values(value=pointer)
                        )
                        if swapped.rowcount != 1:
                            raise ExecutionRefused(code="CHAMPION_CHANGED")
                    else:
                        conn.execute(kv.insert().values(key=CHAMPION_KEY, value=pointer))
                    conn.execute(
                        approvals.update()
                        .where(approvals.c.approval_id == approval_id)
                        .values(state="consumed")
                    )
        except IntegrityError:
            raced = self.get_promotion(effect_key)
            if raced is not None:
                return {**raced, "duplicate": True}
            raise ExecutionRefused(code="CHAMPION_CHANGED") from None
        done = self.get_promotion(effect_key)
        assert done is not None
        return {**done, "duplicate": duplicate}

    # -- audit ---------------------------------------------------------------------
    def audit(
        self,
        event: str,
        *,
        actor: str,
        now: datetime,
        run_id: str | None = None,
        trace_id: str | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                audit.insert().values(
                    ts=_iso(now),
                    run_id=run_id,
                    trace_id=trace_id,
                    actor=actor,
                    event=event,
                    detail=json.dumps(detail or {}, sort_keys=True),
                )
            )

    def list_audit(self, run_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        stmt = audit.select().order_by(audit.c.seq).limit(limit)
        if run_id:
            stmt = stmt.where(audit.c.run_id == run_id)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [{**dict(r._mapping), "detail": json.loads(r.detail)} for r in rows]
