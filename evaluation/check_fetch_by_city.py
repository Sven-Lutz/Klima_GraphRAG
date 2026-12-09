import sqlite3, sys
c = sqlite3.connect("file:" + sys.argv[1].replace("\\", "/") + "?mode=ro", uri=True)
names = {"09161000":"Ingolstadt","09162000":"München","09362000":"Regensburg","09462000":"Bayreuth","09562000":"Erlangen","09563000":"Fürth","09564000":"Nürnberg","09663000":"Würzburg","09761000":"Augsburg"}
q = """select m.municipality_id,
              sum(case when d.fetched_at <  '2026-10-16' then 1 else 0 end),
              sum(case when d.fetched_at >= '2026-10-16' then 1 else 0 end)
       from documents_raw d join municipality_documents m on m.document_id = d.document_id
       group by 1 order by 1"""
print(f"{'City':12s} {'<=15 Oct':>9s} {'November':>9s}")
for mun, before, after in c.execute(q):
    print(f"{names.get(mun, mun):12s} {before:9d} {after:9d}")
