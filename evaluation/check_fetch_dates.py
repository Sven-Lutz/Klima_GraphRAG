import sqlite3, sys
c = sqlite3.connect("file:" + sys.argv[1].replace("\\", "/") + "?mode=ro", uri=True)
print("min/max fetched_at:", c.execute("select min(fetched_at), max(fetched_at) from documents_raw").fetchone())
after = c.execute("select count(*) from documents_raw where fetched_at >= '2026-10-16'").fetchone()[0]
total = c.execute("select count(*) from documents_raw").fetchone()[0]
print(f"fetched after 2026-10-15: {after} of {total}")
for month, n in c.execute("select substr(fetched_at,1,7), count(*) from documents_raw group by 1 order by 1"):
    print("  ", month, n)
