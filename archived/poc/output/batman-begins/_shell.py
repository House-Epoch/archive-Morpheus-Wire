import sqlite3

conn = sqlite3.connect('poc/output/batman-begins/batman-begins.db')
conn.row_factory = sqlite3.Row
db = conn.cursor()

print("Batman Begins DB ready. Use 'db' cursor or 'conn' connection.")
print("Examples:")
print("  db.execute('SELECT * FROM entity_profiles LIMIT 5').fetchall()")
print("  [dict(r) for r in db.execute('SELECT * FROM entity_profiles WHERE entity_name=\"Batman\"').fetchall()]")
print("  db.execute('SELECT name FROM sqlite_master WHERE type=\"table\"').fetchall()")
print("  db.execute('SELECT DISTINCT entity_name FROM entity_profiles').fetchall()")
print()

