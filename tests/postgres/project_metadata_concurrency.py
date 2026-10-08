"""Independent-session PostgreSQL proof for an explicitly marked local fixture.

Only stdlib + an explicitly supplied psql executable are needed. The driver
always connects to 127.0.0.1, never reads a password file, and refuses SQL writes
unless the database name, server address/port and unpredictable fixture marker
all match. Start the isolated server with -c morpheus.fixture_marker=<UUID> and
create an empty morpheus_metadata_contract_<suffix> database first.

The test database is deliberately preserved. The driver creates no server,
container, volume or production connection, and deletes no database or evidence.
Every contender is a distinct psql process/backend. An advisory-lock barrier
keeps the first transaction open until pg_blocking_pids proves the second is
actually blocked; no sleep is used as a claim of concurrency.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import UUID, uuid4

RESULT = "MORPHEUS_RESULT|"
STATE = "MORPHEUS_STATE|"


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def objects(output: str, prefix: str = RESULT) -> list[dict]:
    return [json.loads(line[len(prefix):]) for line in output.splitlines() if line.startswith(prefix)]


class Session:
    def __init__(self, runner: "Runner", label: str):
        self.runner = runner
        self.name = "mw_metadata_" + label + "_" + uuid4().hex[:8]
        self.process = subprocess.Popen(runner.command, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", env=runner.environment)
        runner.sessions.append(self)
        self.send("set application_name=" + literal(self.name) + ";\n"
                  "set statement_timeout='30s';set lock_timeout='20s';\n"
                  "set idle_in_transaction_session_timeout='30s';set timezone='UTC';\n")

    def send(self, sql: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(sql + "\n")
        self.process.stdin.flush()

    def eof(self) -> None:
        if self.process.stdin is not None:
            self.process.stdin.close()
            self.process.stdin = None

    def finish(self, timeout: float = 10) -> tuple[int, str, str]:
        self.eof()
        stdout, stderr = self.process.communicate(timeout=timeout)
        return self.process.returncode, stdout, stderr


class Runner:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.command = [str(args.psql), "--no-password", "-X", "-qAt",
            "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose",
            "-h", "127.0.0.1", "-p", str(args.port), "-U", "postgres", "-d", args.database]
        self.environment = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
        self.environment.update(PGCONNECT_TIMEOUT="3", PGPASSFILE=os.devnull,
            PGSERVICEFILE=os.devnull, PGSSLMODE="disable", PGCLIENTENCODING="UTF8")
        self.sessions: list[Session] = []
        self.evidence: list[dict] = []

    def sql(self, sql: str, *, timeout: float = 15) -> str:
        result = subprocess.run(self.command, input="set timezone='UTC';\n" + sql, capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=self.environment, timeout=timeout)
        if result.returncode:
            raise AssertionError("Isolated fixture SQL failed: " + result.stderr[-5000:])
        return result.stdout

    def preflight(self) -> None:
        result = objects(self.sql("select " + literal(RESULT) + " || jsonb_build_object(\n"
            "'database',current_database(),'user',current_user,'host',host(inet_server_addr()),\n"
            "'port',inet_server_port(),'marker',current_setting('morpheus.fixture_marker',true),\n"
            "'recovery',pg_is_in_recovery(),'read_only',current_setting('transaction_read_only'),\n"
            "'tables',(select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace\n"
            " where c.relkind in ('r','p') and n.nspname not in ('pg_catalog','information_schema')\n"
            " and n.nspname not like 'pg_toast%' and n.nspname not like 'pg_temp%'))::text;"))[0]
        assert result["database"] == self.args.database, "Fixture database mismatch"
        assert result["user"] == "postgres", "Fixture requires the explicit postgres role"
        assert result["host"] == "127.0.0.1", "Fixture must be fixed IPv4 loopback"
        assert result["port"] == self.args.port, "Fixture port mismatch"
        assert result["marker"] == self.args.fixture_marker, "Missing or incorrect fixture marker"
        assert result["recovery"] is False and result["read_only"] == "off", "Fixture is not writable"
        assert result["tables"] == 0, "Refusing a database with existing user tables; preserve it and use a new empty fixture"
        print(json.dumps({"preflight": "passed", "database": self.args.database, "port": self.args.port}), flush=True)

    def setup(self) -> None:
        root = self.args.proposal_root
        self.sql((root / "tests/postgres/project-metadata-schema.sql").read_text(encoding="utf-8"))
        for filename in ["20261008210000_project_metadata_commands.sql",
                         "20261008210100_project_metadata_commands_activation.sql"]:
            self.sql((root / "supabase/migrations" / filename).read_text(encoding="utf-8"))

    def seed(self) -> dict:
        fixture = {"owner": str(uuid4()), "project": "project_" + uuid4().hex, "command": str(uuid4())}
        p, o = literal(fixture["project"]), literal(fixture["owner"])
        self.sql(f"insert into auth.users(id) values({o});\n"
            f"insert into public.user_projects(id,owner_user_id,owner_email,name,manifest_summary)\n"
            f"values({p},{o},'fixture@example.test','Original title','{{\"creationContract\":{{\"state\":\"ready\"}}}}');\n"
            f"insert into public.morpheuswire_projects(id,name,owner_user_id,storage_prefix)\n"
            f"values({p},'Original title',{o},{p});")
        return fixture

    @staticmethod
    def rpc(f: dict, *, command: str | None = None, name: str = "Accepted title") -> str:
        return ("select " + literal(RESULT) + " || public.morpheuswire_rename_project("
            + ",".join([literal(f["project"]), literal(f["owner"]) + "::uuid",
                literal(command or f["command"]) + "::uuid", "0::bigint", literal(name)]) + ")::text;")

    @staticmethod
    def service() -> str:
        return "set role service_role;select set_config('request.jwt.claim.role','service_role',false);"

    def activity(self, name: str) -> dict | None:
        rows = objects(self.sql("select " + literal(RESULT) + " || jsonb_build_object("
            "'pid',pid,'state',state,'wait_type',wait_event_type,'wait_event',wait_event,"
            "'blockers',pg_blocking_pids(pid),'advisory',exists(select 1 from pg_locks l "
            "where l.pid=a.pid and l.locktype='advisory' and l.granted))::text "
            "from pg_stat_activity a where application_name=" + literal(name) + ";"))
        return rows[0] if rows else None

    def wait_for(self, name: str, predicate, reason: str, *, timeout: float = 8) -> dict:
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.activity(name)
            if last is not None and predicate(last):
                return last
            time.sleep(0.05)
        raise AssertionError(f"Did not observe {reason}; last activity={last!r}")

    def state(self, f: dict) -> dict:
        project = literal(f["project"])
        return objects(self.sql("select " + literal(STATE) + " || jsonb_build_object("
            f"'canonical',(select to_jsonb(p) from user_projects p where id={project}),"
            f"'mirror',(select to_jsonb(p) from morpheuswire_projects p where id={project}),"
            "'receipts',(select coalesce(jsonb_agg(to_jsonb(c) order by applied_metadata_revision),'[]'::jsonb) "
            f"from morpheuswire_project_metadata_commands c where project_id={project}))::text;"), STATE)[0]

    def race(self, label: str, left_sql: str, right_sql: str, *, rollback: bool = False,
             right_must_block: bool = True) -> tuple[tuple, tuple, dict]:
        key = int(uuid4().hex[:15], 16)
        barrier = Session(self, label + "_barrier")
        barrier.send(f"select pg_advisory_lock({key}::bigint);")
        owner = self.wait_for(barrier.name, lambda a: a["advisory"], "held coordinator barrier")
        left = Session(self, label + "_left")
        left.send(self.service() + "\nbegin;\n" + left_sql +
            f"\nselect pg_advisory_lock({key}::bigint);select pg_advisory_unlock({key}::bigint);\n" +
            ("rollback;" if rollback else "commit;"))
        left.eof()
        holder = self.wait_for(left.name, lambda a: owner["pid"] in a["blockers"],
            "first transaction waiting after its write")
        right = Session(self, label + "_right")
        right.send(self.service() + "\n" + right_sql)
        right.eof()
        if right_must_block:
            contender = self.wait_for(right.name, lambda a: holder["pid"] in a["blockers"],
                "independent second backend blocked by first writer")
            right_result = None
        else:
            # FK KEY SHARE must allow metadata's NO KEY UPDATE while the first
            # transaction is still held behind the coordinator barrier.
            right_result = right.finish(timeout=8)
            assert right_result[0] == 0, right_result[2]
            assert holder["pid"] == self.activity(left.name)["pid"]
            assert owner["pid"] in self.activity(left.name)["blockers"]
            contender = {"completed_before_barrier_release": True}
        barrier.send(f"select pg_advisory_unlock({key}::bigint);")
        barrier_result = barrier.finish()
        assert barrier_result[0] == 0, barrier_result[2]
        left_result = left.finish()
        if right_result is None:
            right_result = right.finish()
        assert left_result[0] == 0, left_result[2]
        return left_result, right_result, {"holder": holder, "contender": contender}

    def record(self, name: str, f: dict, observed: dict) -> None:
        state = self.state(f)
        evidence = {"case": name, "project_id": f["project"], "sessions": observed, "state": state}
        self.evidence.append(evidence)
        print(json.dumps(evidence, ensure_ascii=False), flush=True)

    def run_cases(self) -> None:
        f = self.seed()
        left, right, observed = self.race("cas", self.rpc(f), self.rpc(f, command=str(uuid4()), name="Losing title"))
        assert objects(left[1])[0]["replayed"] is False
        assert right[0] != 0 and re.search(r"PT409:\s+project_metadata_conflict", right[2]), right
        state = self.state(f)
        assert len(state["receipts"]) == 1 and state["canonical"]["metadata_revision"] == 1
        assert state["canonical"]["name"] == state["mirror"]["name"] == "Accepted title"
        self.record("same_revision_one_winner", f, observed)

        f = self.seed()
        left, right, observed = self.race("replay", self.rpc(f), self.rpc(f))
        assert right[0] == 0, right[2]
        first, second = objects(left[1])[0], objects(right[1])[0]
        assert first["replayed"] is False and second["replayed"] is True
        assert first["receipt"] == second["receipt"]
        assert len(self.state(f)["receipts"]) == 1
        self.record("same_command_concurrent_replay", f, observed)

        f = self.seed()
        upsert = ("insert into public.morpheuswire_projects(id,name,owner_user_id,storage_prefix,metadata) values("
            + ",".join([literal(f["project"]), "'Original title'", literal(f["owner"]), literal(f["project"]),
                "'{\"compatibility\":\"late retry\"}'::jsonb"]) + ") "
            "on conflict(id) do update set name=excluded.name,metadata=excluded.metadata "
            "returning " + literal(RESULT) + " || jsonb_build_object('name',name,'metadata',metadata)::text;")
        _, right, observed = self.race("stale_upsert", self.rpc(f), upsert)
        assert right[0] == 0, right[2]
        result = objects(right[1])[0]
        assert result == {"name": "Accepted title", "metadata": {"compatibility": "late retry"}}, result
        state = self.state(f)
        assert state["canonical"]["name"] == state["mirror"]["name"] == "Accepted title"
        assert len(state["receipts"]) == 1
        self.record("stale_upsert_waits_without_reverting_name", f, observed)

        f = self.seed()
        old_write = "update public.morpheuswire_projects set name='stale old name',metadata='{\"compatibility\":\"first\"}' where id=" + literal(f["project"]) + ";"
        _, right, observed = self.race("mirror_first", old_write, self.rpc(f))
        assert right[0] == 0, right[2]
        state = self.state(f)
        assert state["mirror"]["metadata"] == {"compatibility": "first"}
        assert state["canonical"]["name"] == state["mirror"]["name"] == "Accepted title"
        assert len(state["receipts"]) == 1
        self.record("mirror_first_has_no_reverse_canonical_lock", f, observed)

        f = self.seed()
        left, right, observed = self.race("rollback", self.rpc(f), self.rpc(f), rollback=True)
        assert right[0] == 0, right[2]
        provisional, committed = objects(left[1])[0], objects(right[1])[0]
        assert committed["replayed"] is False
        assert provisional["receipt"]["committed_at"] != committed["receipt"]["committed_at"]
        state = self.state(f)
        assert len(state["receipts"]) == 1
        assert state["receipts"][0]["committed_at"] == committed["receipt"]["committed_at"]
        self.record("uncommitted_command_rollback_allows_same_identity_retry", f, observed)

        f = self.seed()
        membership = "insert into public.morpheuswire_project_memberships(project_id,user_id) values(" + literal(f["project"]) + "," + literal(f["owner"]) + ");"
        _, right, observed = self.race("fk_key_share", membership, self.rpc(f), right_must_block=False)
        assert right[0] == 0 and objects(right[1])[0]["replayed"] is False
        assert len(self.state(f)["receipts"]) == 1
        self.record("foreign_key_key_share_does_not_block_metadata", f, observed)

    def cleanup_processes(self) -> None:
        # Stop only this driver's client processes. Server, database, volume and
        # committed evidence remain available for review, including on failure.
        for session in self.sessions:
            if session.process.poll() is None:
                session.process.terminate()
        for session in self.sessions:
            if session.process.poll() is None:
                try:
                    session.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    session.process.kill()
                    session.process.wait(timeout=3)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--psql", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--fixture-marker", required=True)
    parser.add_argument("--proposal-root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    if not args.psql.is_file() or not 1024 <= args.port <= 65535:
        parser.error("Explicit psql executable and high loopback port are required")
    if not re.fullmatch(r"morpheus_metadata_contract_[A-Za-z0-9_]{1,32}", args.database) or len(args.database) > 63:
        parser.error("Use a new empty morpheus_metadata_contract_<suffix> fixture database")
    try:
        if str(UUID(args.fixture_marker)) != args.fixture_marker:
            raise ValueError
    except (ValueError, TypeError):
        parser.error("The isolated server's canonical UUID fixture marker is required")
    runner = Runner(args)
    try:
        runner.preflight()
        runner.setup()
        runner.run_cases()
        print(json.dumps({"outcome": "passed", "cases": len(runner.evidence),
            "database_preserved": args.database, "port": args.port}), flush=True)
    finally:
        runner.cleanup_processes()


if __name__ == "__main__":
    main()
