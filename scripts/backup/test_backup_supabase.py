"""Offline parts of the backup script. Run: python -m pytest scripts/backup -p no:django -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import backup_supabase as b  # noqa: E402


def test_the_transaction_pooler_becomes_the_session_pooler():
    parts = b.session_dsn_parts('postgresql://postgres.abc:p%40ss@aws-1-x.pooler.supabase.com:6543/postgres')
    assert parts == {'host': 'aws-1-x.pooler.supabase.com', 'port': 5432, 'user': 'postgres.abc', 'password': 'p@ss',
                     'dbname': 'postgres'}


def test_other_hosts_keep_their_port():
    assert b.session_dsn_parts('postgresql://u:p@localhost:6543/db')['port'] == 6543


def test_a_sharp_drop_is_flagged_and_noise_is_not():
    previous = {'public.exams': 100, 'public.marks': 1000, 'public.drafts': 6, 'public.gone': 3}
    current = {'public.exams': 95, 'public.marks': 400, 'public.drafts': 2}
    drops = b.compare_counts(previous, current)
    assert [d['table'] for d in drops] == ['public.gone', 'public.marks']
    assert drops[1]['note'] == '-600 rows (60%)'


def test_only_the_newest_good_backups_are_kept():
    names = ['2026-01-01', '2026-02-01', '2026-03-01', '2026-03-01_101500', '2026-02-15_FAILED', '2026-03-05_FAILED',
             'my notes', '2026-1-1']
    # The two good runs of 1 March are the newest two; a failed run newer than them stays so it can be read.
    assert b.folders_to_delete(names, keep=2) == ['2026-01-01', '2026-02-01', '2026-02-15_FAILED']


def test_nothing_is_deleted_before_there_is_a_good_backup():
    assert b.folders_to_delete(['2026-03-05_FAILED'], keep=12) == []


def test_env_reading_strips_quotes_and_skips_comments(tmp_path):
    env = tmp_path / '.env'
    env.write_text('# DATABASE_URL=old\nDATABASE_URL="postgres://x"\nSUPABASE_BUCKET = atten-reg\n', encoding='utf-8')
    assert b.read_env(env) == {'DATABASE_URL': 'postgres://x', 'SUPABASE_BUCKET': 'atten-reg'}
