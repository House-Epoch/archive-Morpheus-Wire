"""Real concurrent PostgreSQL dispatch guard proof, isolated from cloud/providers.

Uses the production budget migration and submission RPC, with minimal fixtures
for the surrounding project/slot registries. No Supabase recovery claim.
"""
import concurrent.futures
import json
import uuid
from sequential_frame_position_probe import FramePositionPostgresTests, ROOT


class DispatchTests(FramePositionPostgresTests):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sql('''drop table morpheuswire_production_frame_slots cascade;
          drop table morpheuswire_production_runs cascade;
          drop table morpheuswire_production_budgets cascade;
          create schema auth; create table auth.users(id uuid primary key);
          create table user_projects(id text primary key,owner_user_id uuid);
          create table morpheuswire_pipeline_jobs(id uuid primary key);
          create table morpheuswire_project_assets(id uuid primary key,project_id text,
            asset_kind text,checksum_sha256 text,byte_size bigint,storage_bucket text,storage_object_path text);
          create table morpheuswire_outbox_events(id uuid default gen_random_uuid(),run_id uuid,
            stage_key text,event_type text,payload jsonb,created_at timestamptz default now());
          create table morpheuswire_project_execution_fences(project_id text primary key,status text,
            lease_token uuid,fence_version bigint,owner_job_id uuid,expires_at timestamptz);
          create table morpheuswire_production_runs(run_id uuid primary key,context jsonb);
          create table morpheuswire_production_frame_slots(run_id uuid,frame_id text,accepted_take_id uuid);
          create table morpheuswire_production_clip_slots(run_id uuid,clip_id text);
          grant usage on schema public,auth to service_role;
          grant select,insert,update on all tables in schema public,auth to service_role;''')
        for file in ('20260905120000_ms_production_budget.sql', '20260913195258_ms_frame_dispatch_positions.sql'):
            cls.sql((ROOT / 'supabase/migrations' / file).read_text(encoding='utf-8'))

    def fixture(self, legacy=False):
        run, owner, job, fence = [str(uuid.uuid4()) for _ in range(4)]
        plan = dict(budget_revision='b', tariff_revision='t', authorized_micro_usd=1000,
          repair_hold_micro_usd=0,image_attempt_cap=20,video_attempt_cap=5,agent_call_cap=20,
          generated_video_ms_cap=10000,delivered_video_ms_cap=10000,per_image_attempt_cap=5,
          per_clip_attempt_cap=5,contract_repair_call_cap=2,semantic_replan_cap=2,upper_frames=10)
        self.sql(f"""insert into auth.users values('{owner}');
          insert into user_projects values('{run}','{owner}');
          insert into morpheuswire_pipeline_jobs values('{job}');
          insert into morpheuswire_project_execution_fences values('{run}','held','{fence}',1,'{job}',now()+interval '1 hour');
          set role service_role;
          select morpheuswire_create_production_budget('{run}','{run}','{owner}','{json.dumps(plan)}','{{"budget_revision":"b"}}');
          insert into morpheuswire_production_runs values('{run}','{json.dumps({} if legacy else {'sequential_policy': {'frame_budget': 1}})}');
          insert into morpheuswire_production_frame_slots values('{run}','a',null),('{run}','b',null);
          insert into morpheuswire_production_clip_slots values('{run}','clip');""")
        return run, owner, job, fence

    def reserve(self, fixture, target, category='image'):
        run, owner, _, _ = fixture
        attempt = str(uuid.uuid4())
        tariff = dict(revision='t',provider='fixture',model='fixture',operation='generate',
          meters=[dict(name='request',maximum_quantity=1,micro_usd_per_unit=10,units_per_price=1)],maximum_micro_usd=10)
        self.sql(f"""set role service_role; select morpheuswire_reserve_production_attempt(
          '{run}','{owner}','{attempt}','{target}','{category}',false,'{'a'*64}',
          '{json.dumps(tariff)}','{{"budget_revision":"b"}}',10,0,'normal');""")
        return attempt

    def begin(self, fixture, attempt, repeatable=False):
        run, owner, job, fence = fixture
        isolation = f"begin isolation level repeatable read; select id from morpheuswire_production_budgets where id='{run}'; select pg_sleep(.3);" if repeatable else 'begin;'
        return self.sql(f"""set role service_role; {isolation}
          select morpheuswire_begin_production_submission('{run}','{owner}','{attempt}','{job}','{fence}',1,'{'a'*64}');
          select pg_sleep(.2); commit;""", check=False)

    def test_last_position_before_any_frame_is_accepted(self):
        for isolation in (False, True):
            fixture = self.fixture()
            attempts = [self.reserve(fixture, target) for target in ('a', 'b')]
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda a: self.begin(fixture, a, isolation), attempts))
            self.assertEqual(sum(r.returncode == 0 for r in results), 1)
            self.assertTrue(any('production_frame_budget_exhausted' in r.stderr or 'could not serialize access' in r.stderr for r in results))
            self.assertEqual(self.sql(f"select count(*) from morpheuswire_frame_dispatch_positions where run_id='{fixture[0]}'").stdout.strip(), '1')

    def test_director_and_image_share_position_unknown_keeps_position(self):
        fixture = self.fixture()
        director = self.reserve(fixture, 'a:director', 'agent')
        self.assertEqual(self.begin(fixture, director).returncode, 0)
        replay = self.begin(fixture, director)
        self.assertIn('"may_submit": false', replay.stdout)
        self.assertEqual(self.begin(fixture, self.reserve(fixture, 'a')).returncode, 0)
        self.assertIn('production_frame_budget_exhausted', self.begin(fixture, self.reserve(fixture, 'b:director', 'agent')).stderr)
        self.assertEqual(self.begin(fixture, self.reserve(fixture, 'clip:director', 'agent')).returncode, 0)

    def test_legacy_run_is_unchanged(self):
        fixture = self.fixture(legacy=True)
        for target in ('a', 'b'):
            self.assertEqual(self.begin(fixture, self.reserve(fixture, target)).returncode, 0)

    def test_paused_budget_and_stale_fence_cannot_consume_position(self):
        fixture = self.fixture()
        attempt = self.reserve(fixture, 'a')
        self.sql(f"update morpheuswire_project_execution_fences set expires_at=now()-interval '1 second' where project_id='{fixture[0]}'")
        self.assertIn('production_stale_fence', self.begin(fixture, attempt).stderr)
        self.sql(f"update morpheuswire_production_budgets set state='paused' where id='{fixture[0]}'")
        self.assertNotEqual(self.begin(fixture, attempt).returncode, 0)
        self.assertEqual(self.sql(f"select count(*) from morpheuswire_frame_dispatch_positions where run_id='{fixture[0]}'").stdout.strip(), '0')


if __name__ == '__main__':
    # The parent supplies the disposable Docker transport, not its slot tests.
    import unittest
    suite = unittest.TestSuite(DispatchTests(name) for name in DispatchTests.__dict__ if name.startswith('test_'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
