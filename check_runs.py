import sqlite3

db_path = 'experiments/kestrel.sqlite3'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Check if runs table exists
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='runs'")
runs_table = cursor.fetchone()
print('runs table exists:', runs_table is not None)

if runs_table:
    cursor.execute("SELECT * FROM runs")
    rows = cursor.fetchall()
    print(f'\n runs table has {len(rows)} rows:')
    for row in rows:
        print(' ', row)

# Also check for running/pending runs
cursor.execute("SELECT * FROM runs WHERE status IN ('running','pending')")
running = cursor.fetchall()
print(f'\nRunning/pending runs: {len(running)}')
for row in running:
    print(' ', row)

conn.close()