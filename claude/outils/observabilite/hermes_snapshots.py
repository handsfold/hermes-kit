#!/usr/bin/env python3
"""Deltas de cumuls Hermès. Zéro modèle, zéro réseau, aucune donnée de prompt.
Le premier relevé est une base, jamais une dépense du jour reconstituée.
Un intervalle traversant minuit reste explicitement incertain.
"""
import json
import hashlib
import sqlite3
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

COUNTERS=('input_tokens','output_tokens','cache_read_tokens','cache_write_tokens')
TZ=ZoneInfo('Asia/Bangkok')


def snapshot(db, rows, observed_at, profile='default'):
    db.execute('CREATE TABLE IF NOT EXISTS hermes_baselines_v2 (key TEXT PRIMARY KEY, observed_at TEXT, counters TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS hermes_deltas_v2 (key TEXT, observed_at TEXT, previous_at TEXT, day TEXT, model TEXT, provider TEXT, input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER, boundary_uncertain INTEGER, counter_reset INTEGER, profile TEXT, PRIMARY KEY(key,observed_at))')
    if 'profile' not in {c[1] for c in db.execute('PRAGMA table_info(hermes_deltas_v2)')}:
        db.execute('ALTER TABLE hermes_deltas_v2 ADD COLUMN profile TEXT')
    db.execute('CREATE TABLE IF NOT EXISTS hermes_tracking_v2 (id INTEGER PRIMARY KEY CHECK(id=1), started_at TEXT)')
    db.execute('CREATE TABLE IF NOT EXISTS hermes_profile_tracking (profile TEXT PRIMARY KEY, started_at TEXT, checked_at TEXT NOT NULL, status TEXT NOT NULL)')
    if profile == 'default':
        previous_start=db.execute('SELECT MIN(observed_at) FROM hermes_baselines_v2').fetchone()[0]
        db.execute('INSERT OR IGNORE INTO hermes_tracking_v2 VALUES(1,?)',(previous_start or observed_at,))
        started_at=db.execute('SELECT started_at FROM hermes_tracking_v2 WHERE id=1').fetchone()[0]
    else:
        db.execute('INSERT INTO hermes_profile_tracking VALUES(?,?,?,?) ON CONFLICT(profile) DO UPDATE SET started_at=COALESCE(hermes_profile_tracking.started_at,excluded.started_at)',(profile,observed_at,observed_at,'ok'))
        started_at=db.execute('SELECT started_at FROM hermes_profile_tracking WHERE profile=?',(profile,)).fetchone()[0]
    db.execute('INSERT INTO hermes_profile_tracking VALUES(?,?,?,?) ON CONFLICT(profile) DO UPDATE SET checked_at=excluded.checked_at,status=excluded.status',(profile,started_at,observed_at,'ok'))
    for r in rows:
        parts=[r.get(k,'') for k in ('session_id','model','billing_provider','billing_base_url','billing_mode','task')]
        # Keep the deployed default keys; namespace all additional sources.
        if profile != 'default':
            parts.insert(0,profile)
        key=hashlib.sha256(json.dumps(parts,separators=(',',':')).encode()).hexdigest()
        current=[int(r[k] or 0) for k in COUNTERS]
        old=db.execute('SELECT observed_at,counters FROM hermes_baselines_v2 WHERE key=?',(key,)).fetchone()
        if not old and observed_at>started_at and r.get('first_seen') is not None:
            try:
                first=r['first_seen']
                created=(datetime.fromtimestamp(first,ZoneInfo('Asia/Bangkok')) if isinstance(first,(int,float)) else datetime.fromisoformat(first.replace('Z','+00:00')))
                if created>=datetime.fromisoformat(started_at): old=(created.isoformat(),json.dumps([0]*4))
            except (ValueError,TypeError,OverflowError): pass
        if old:
            previous=json.loads(old[1]); reset=any(a<b for a,b in zip(current,previous))
            delta=[a-b for a,b in zip(current,previous)] if not reset else [0]*4
            if any(delta) or reset:
                boundary=old[0][:10]!=observed_at[:10]
                db.execute('INSERT OR IGNORE INTO hermes_deltas_v2 (key,observed_at,previous_at,day,model,provider,input_tokens,output_tokens,cache_read_tokens,cache_write_tokens,boundary_uncertain,counter_reset,profile) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(key,observed_at,old[0],observed_at[:10],r['model'],r.get('billing_provider'),*delta,int(boundary),int(reset),profile))
        db.execute('INSERT OR REPLACE INTO hermes_baselines_v2 VALUES(?,?,?)',(key,observed_at,json.dumps(current)))
    db.commit()


def collect_ceo(db, journal):
    # Distinct source: the plugin's raw input may include cached tokens.
    # Never mix it with the native deltas or copy topic/text fields.
    db.execute('CREATE TABLE IF NOT EXISTS ceo_profile_usage (event_at REAL PRIMARY KEY, day TEXT NOT NULL, profile TEXT NOT NULL, input_reported INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER)')
    try:
        stream=journal.open(encoding='utf-8')
    except FileNotFoundError:
        return
    with stream:
        for line in stream:
            if not line.endswith('\n'):
                continue  # concurrent append, pick it up next time
            try:
                event=json.loads(line)
                if not isinstance(event,dict) or event.get('type') != 'appel':
                    continue
                at=event.get('t')
                if type(at) not in (int,float) or not 0 < at < 253402200000:
                    continue
                day=datetime.fromtimestamp(at,TZ).date().isoformat()
            except (ValueError, OSError, OverflowError):
                continue
            counters=[n if type(n) is int and 0 <= n <= 2**63-1 else None for n in (event.get(k) for k in ('entree','sortie','cache_lu','cache_ecrit'))]
            db.execute('INSERT OR IGNORE INTO ceo_profile_usage VALUES(?,?,?,?,?,?,?)',(at,day,'ceo',*counters))
    db.commit()


def collect(home, db_path):
    root=Path(home)/'.hermes'
    sources=[('default',root/'state.db')]+[(p,root/'profiles'/p/'state.db') for p in ('ami','hunter')]
    observed_at=datetime.now(TZ).isoformat()
    db=sqlite3.connect(db_path)
    seen=set()
    try:
        for profile,path in sources:
            try:
                stat=path.stat()
                identity=(stat.st_dev,stat.st_ino)
                if identity in seen:
                    raise ValueError('shared source')
                source=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
                source.row_factory=sqlite3.Row
                try: rows=[dict(r) for r in source.execute('SELECT * FROM session_model_usage')]
                finally: source.close()
            except (OSError,sqlite3.Error,ValueError):
                if profile == 'default':
                    raise
                status='source_unavailable'
                db.execute('INSERT INTO hermes_profile_tracking VALUES(?,?,?,?) ON CONFLICT(profile) DO UPDATE SET checked_at=excluded.checked_at,status=excluded.status',(profile,None,observed_at,status))
                db.commit()
                continue
            seen.add(identity)
            snapshot(db,rows,observed_at,profile)
        collect_ceo(db,root/'ceo'/'journal.jsonl')
    finally: db.close()


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--home',required=True);p.add_argument('--db',required=True);a=p.parse_args()
    collect(a.home,a.db)
