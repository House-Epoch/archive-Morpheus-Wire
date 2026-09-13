"""Disposable real PostgreSQL guard tests; never connects to Supabase.

Run directly with Python. Docker must already have postgres:17-alpine. Only the
container created here is removed. No host port, credential, or volume is used.
Schema fixtures isolate the new triggers; full acceptance RPC proof is separate.
"""
import concurrent.futures
import json
import subprocess
import time
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / 'supabase/migrations/20260913105750_ms_sequential_frame_position_guard.sql'


class FramePositionPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.container = subprocess.check_output(['docker', 'run', '--pull', 'never', '--rm', '-d',
            '--network', 'none', '-e', 'POSTGRES_PASSWORD=offline-fixture',
            '--label', 'morpheus.test=sequential-frame-position', 'postgres:17-alpine'], text=True).strip()
        cls.addClassCleanup(lambda: subprocess.run(['docker', 'rm', '-f', cls.container], capture_output=True))
        for _ in range(60):
            ready = subprocess.run(['docker', 'exec', cls.container, 'pg_isready', '-U', 'postgres'], capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(.25)
        else:
            raise RuntimeError('Disposable PostgreSQL did not start')
        cls.sql('''create role anon; create role authenticated; create role service_role;
            create table morpheuswire_production_budgets(id uuid primary key, updated_at timestamptz default now());
            create table morpheuswire_production_runs(run_id uuid primary key, context jsonb not null);
            create table morpheuswire_production_frame_slots(run_id uuid,frame_id text,accepted_take_id uuid,
                primary key(run_id,frame_id));''')
        cls.sql(MIGRATION.read_text(encoding='utf-8'))

    @classmethod
    def sql(cls, sql, check=True):
        result = subprocess.run(['docker', 'exec', '-i', cls.container, 'psql', '-X', '-U', 'postgres',
            '-v', 'ON_ERROR_STOP=1', '-At'], input=sql, text=True, capture_output=True)
        if check and result.returncode:
            raise AssertionError(result.stderr)
        return result

    def run_fixture(self, budget=1, legacy=False):
        run = str(uuid.uuid4())
        policy = {'format': 'ms.sequential_direction/v1', 'story_profile': 'storyatom.semantic_only/v1',
            'frame_budget': budget, 'story_revision': 'story', 'aspect_ratio': '16:9',
            'preferred_video_resolution': '480p', 'delivery_video_resolution': '1080p',
            'finishing_policy': 'upscale_selected_if_qualified', 'context_layout': 'ms.director_context_layout/v2'}
        context = {'revision_stamp': {'story_revision': 'story'}}
        if not legacy:
            context['sequential_policy'] = policy
        self.sql(f"insert into morpheuswire_production_budgets(id) values('{run}'); "
                 f"insert into morpheuswire_production_runs values('{run}','{json.dumps(context)}'); "
                 f"insert into morpheuswire_production_frame_slots values('{run}','frame_a',null),('{run}','frame_b',null);")
        return run, context

    def select(self, run, frame, take=None, delay=False):
        take = take or str(uuid.uuid4())
        return self.sql(f"begin; update morpheuswire_production_frame_slots set accepted_take_id='{take}' "
            f"where run_id='{run}' and frame_id='{frame}'; " + ('select pg_sleep(0.3); ' if delay else '') + 'commit;', check=False)

    def test_concurrent_last_position_admits_only_one(self):
        run, _ = self.run_fixture()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.select, run, frame, delay=True) for frame in ('frame_a', 'frame_b')]
            results = [f.result() for f in futures]
        self.assertEqual(sum(r.returncode == 0 for r in results), 1)
        self.assertIn('production_frame_budget_exhausted', ''.join(r.stderr for r in results))
        self.assertEqual(self.sql(f"select count(*) from morpheuswire_production_frame_slots where run_id='{run}' and accepted_take_id is not null").stdout.strip(), '1')

    def test_reacceptance_retake_and_reuse_count_positions(self):
        run, _ = self.run_fixture()
        take = str(uuid.uuid4())
        self.assertEqual(self.select(run, 'frame_a', take).returncode, 0)
        self.assertEqual(self.select(run, 'frame_a', take).returncode, 0)
        self.assertEqual(self.select(run, 'frame_a').returncode, 0)
        self.assertNotEqual(self.select(run, 'frame_b', take).returncode, 0)

    def test_rollback_releases_position(self):
        run, _ = self.run_fixture()
        self.sql(f"begin; update morpheuswire_production_frame_slots set accepted_take_id='{uuid.uuid4()}' where run_id='{run}' and frame_id='frame_a'; rollback;")
        self.assertEqual(self.select(run, 'frame_b').returncode, 0)

    def test_policy_cannot_be_removed_or_reinterpreted(self):
        run, context = self.run_fixture()
        for value in ({}, {**context, 'sequential_policy': {**context['sequential_policy'], 'frame_budget': 2}}):
            result = self.sql(f"update morpheuswire_production_runs set context='{json.dumps(value)}' where run_id='{run}'", check=False)
            self.assertIn('production_sequential_policy_immutable', result.stderr)

    def test_legacy_run_cannot_be_opted_in_after_creation(self):
        run, _ = self.run_fixture(legacy=True)
        _, context = self.run_fixture()
        result = self.sql(f"update morpheuswire_production_runs set context='{json.dumps(context)}' where run_id='{run}'", check=False)
        self.assertIn('production_sequential_policy_requires_new_run', result.stderr)

    def test_invalid_initial_policy_is_rejected(self):
        _, context = self.run_fixture()
        for value in (0, -1, True, 1.5, '8', None):
            with self.subTest(value=value):
                context['sequential_policy']['frame_budget'] = value
                result = self.sql(f"insert into morpheuswire_production_runs values('{uuid.uuid4()}','{json.dumps(context)}')", check=False)
                self.assertIn('production_sequential_policy_invalid', result.stderr)

    def test_repeatable_read_cannot_admit_from_stale_snapshot(self):
        run, _ = self.run_fixture()
        def choose(frame):
            return self.sql(f"begin isolation level repeatable read; select * from morpheuswire_production_budgets where id='{run}'; select pg_sleep(0.3); update morpheuswire_production_frame_slots set accepted_take_id='{uuid.uuid4()}' where run_id='{run}' and frame_id='{frame}'; commit;", check=False)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(choose, ['frame_a', 'frame_b']))
        self.assertEqual(sum(r.returncode == 0 for r in results), 1)
        self.assertTrue(any('could not serialize access' in r.stderr or 'production_frame_budget_exhausted' in r.stderr for r in results))

    def test_legacy_runs_keep_existing_semantics(self):
        run, _ = self.run_fixture(legacy=True)
        self.assertEqual(self.select(run, 'frame_a').returncode, 0)
        self.assertEqual(self.select(run, 'frame_b').returncode, 0)

    def test_public_roles_cannot_execute_guard(self):
        result = self.sql("select has_function_privilege('anon','morpheuswire_guard_selected_frame_position()','execute'), has_function_privilege('authenticated','morpheuswire_guard_selected_frame_position()','execute');")
        self.assertEqual(result.stdout.strip(), 'f|f')


if __name__ == '__main__':
    unittest.main(verbosity=2)
