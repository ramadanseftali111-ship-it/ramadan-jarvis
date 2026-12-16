"""Offline restore of a database backup.

Stop the server first, then:
    python scripts/restore_backup.py <backup-name> [--db <database path>]

The current database is always copied to pre-restore-*.sqlite3 in the backup
folder before it is overwritten.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.backup import restore_backup
from lib.sqlite_runtime import SQLiteRuntime

parser = argparse.ArgumentParser(description="Restore a RAMADAN J.A.R.V.I.S. database backup.")
parser.add_argument("name", help="backup file name, e.g. jarvis-20261216-101500-123456.sqlite3")
parser.add_argument("--db", default=None, help="database path (default: JARVIS_SQLITE_PATH or the platform default)")
args = parser.parse_args()

runtime = SQLiteRuntime(args.db) if args.db else SQLiteRuntime()
result = restore_backup(runtime, args.name)
print(f"geri yüklendi   : {result['restored']}")
print(f"mevcut kopya    : {result['safety_copy']}")
