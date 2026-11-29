import sqlite3

db_path = 'orchestrator/kestrel.sqlite3'
conn = sqlite3.connect(db_path)
cursor = conn.cursor()

cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print('Tables:', tables)

for table in tables:
    table_name = table[0]
    cursor.execute(f'SELECT * FROM {table_name} LIMIT 10')
    rows = cursor.fetchall()
    print(f'\n{table_name}:')
    for row in rows:
        print(' ', row)

conn.close()