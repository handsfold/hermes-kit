import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

if not Path(__file__).with_name('hermes_snapshots.py').is_file():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'observabilite'))
import hermes_snapshots as h

class SnapshotTests(unittest.TestCase):
    def row(self,n):
        return {'session_id':'s','model':'gpt-test','billing_provider':'openai-codex',
                'input_tokens':n,'output_tokens':2,'cache_read_tokens':5,'cache_write_tokens':0}
    def test_baseline_is_never_backfilled_as_today(self):
        db=sqlite3.connect(':memory:');h.snapshot(db,[self.row(100)],'2026-11-13T10:00:00+07:00')
        self.assertEqual(db.execute('select count(*) from hermes_deltas_v2').fetchone()[0],0)
        h.snapshot(db,[self.row(105)],'2026-11-13T10:10:00+07:00')
        h.snapshot(db,[self.row(105)],'2026-11-13T10:20:00+07:00')
        self.assertEqual(db.execute('select sum(input_tokens),count(*) from hermes_deltas_v2').fetchone(),(5,1))
    def test_midnight_and_counter_reset_are_explicit(self):
        db=sqlite3.connect(':memory:');h.snapshot(db,[self.row(100)],'2026-11-13T23:55:00+07:00')
        h.snapshot(db,[self.row(105)],'2026-11-14T00:05:00+07:00')
        self.assertEqual(db.execute('select boundary_uncertain from hermes_deltas_v2').fetchone()[0],1)
        h.snapshot(db,[self.row(1)],'2026-11-14T00:15:00+07:00')
        self.assertEqual(db.execute('select counter_reset,input_tokens from hermes_deltas_v2 order by observed_at desc').fetchone(),(1,0))

    def test_distinct_tasks_and_billing_routes_never_mix_counters(self):
        db=sqlite3.connect(':memory:')
        a=self.row(100); a.update(task='main',billing_base_url='route-a',billing_mode='subscription')
        b=self.row(2); b.update(task='compression',billing_base_url='route-a',billing_mode='subscription')
        c=self.row(50); c.update(task='main',billing_base_url='route-b',billing_mode='api')
        h.snapshot(db,[a,b,c],'2026-11-13T10:00:00+07:00')
        h.snapshot(db,[a,b,c],'2026-11-13T10:10:00+07:00')
        self.assertEqual(db.execute('select count(*) from hermes_deltas_v2').fetchone()[0],0)
        b['input_tokens']+=3
        h.snapshot(db,[a,b,c],'2026-11-13T10:20:00+07:00')
        self.assertEqual(db.execute('select sum(input_tokens),sum(counter_reset) from hermes_deltas_v2').fetchone(),(3,0))

    def test_new_session_after_tracking_start_is_counted(self):
        db=sqlite3.connect(':memory:')
        h.snapshot(db,[self.row(100)],'2026-11-13T10:00:00+07:00')
        new=self.row(7);new['session_id']='new';new['first_seen']='2026-11-13T10:05:00+07:00'
        h.snapshot(db,[self.row(100),new],'2026-11-13T10:10:00+07:00')
        self.assertEqual(db.execute('select sum(input_tokens) from hermes_deltas_v2').fetchone()[0],7)
        self.assertEqual(db.execute('select started_at from hermes_tracking_v2').fetchone()[0],'2026-11-13T10:00:00+07:00')

    def test_migrate_without_relabeling_and_namespace_profiles(self):
        db=sqlite3.connect(':memory:')
        t0,t1,t2=[f'2026-11-13T10:{m}:00+07:00' for m in ('00','10','20')]
        h.snapshot(db,[self.row(10)],t0)
        h.snapshot(db,[self.row(11)],t1)
        db.execute('ALTER TABLE hermes_deltas_v2 DROP COLUMN profile')
        for profile in ('ami','hunter'):
            historic=dict(self.row(500),first_seen=t0)
            h.snapshot(db,[historic],t1,profile)
            h.snapshot(db,[dict(historic,input_tokens=503 if profile=='ami' else 507)],t2,profile)
        h.snapshot(db,[self.row(13)],t2)
        self.assertEqual(db.execute('select profile,input_tokens from hermes_deltas_v2 order by input_tokens').fetchall(),[(None,1),('default',2),('ami',3),('hunter',7)])

    def test_ceo_only_imports_completed_records_without_content_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            j=Path(d)/'journal.jsonl'
            event={'t':1797730000,'type':'appel','topic':'SENTINEL','entree':13,'sortie':0,'cache_lu':9}
            j.write_text(json.dumps(event)+'\n'+json.dumps(dict(event,t=1797730001,type='message'))+'\n'+json.dumps(dict(event,t=1797730002)))
            db=sqlite3.connect(':memory:')
            h.collect_ceo(db,j)
            h.collect_ceo(db,j)
            self.assertEqual(db.execute('select profile,input_reported,output_tokens,cache_read_tokens,cache_write_tokens from ceo_profile_usage').fetchall(),[('ceo',13,0,9,None)])
            self.assertNotIn('SENTINEL','\n'.join(db.iterdump()))
            with j.open('a') as stream: stream.write('\n')
            h.collect_ceo(db,j)
            self.assertEqual(db.execute('select count(*) from ceo_profile_usage').fetchone(),(2,))

if __name__=='__main__':unittest.main()
