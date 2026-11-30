import sqlite3
import os

db_path = os.path.join(".", "experiments", "kestrel.sqlite3")
conn = sqlite3.connect(db_path)
cursor = conn.cursor()
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print('Tables:', tables)
if tables:
    for table in tables:
        table_name = table[0]
        cursor.execute(f'SELECT * FROM {table_name} LIMIT 5')
        rows = cursor.fetchall()
        print(f'  {table_name}: {rows}')
    # Get latest runs
    cursor.execute('SELECT run_id, status, stage FROM runs ORDER BY id DESC LIMIT 5')
    rows = cursor.fetchall()
    print(f'Latest runs: {rows}')
conn.close()