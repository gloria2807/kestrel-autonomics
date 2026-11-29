import time
import sqlite3
from common import db

# Mark the active run as interrupted so a new one can start
run_id = 'run_20261129_034930_753cd9'

# Update the run status to interrupted
db.execute("UPDATE runs SET status='interrupted', updated_at=? WHERE id=?", 
           (time.time(), run_id))
db.log_event(run_id, "run_interrupted", 
             "Marked interrupted to allow new runs (previous Sentinel schedule run cleared)", 
             "warning")

# Also update any associated experiments to cancelled
db.execute("UPDATE experiments SET status='cancelled', error='run interrupted by user' "
           "WHERE run_id=? AND status IN ('pending','running')", (run_id,))

print(f"Run {run_id} marked as interrupted")
print("Associated experiments cancelled")

# Verify
cursor = db.one("SELECT * FROM runs WHERE id=?", (run_id,))
print(f"\nUpdated run status: {cursor['status']}, stage: {cursor['stage']}")