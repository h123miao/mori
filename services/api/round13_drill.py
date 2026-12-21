"""Opt-in local simulation, no external model or uploaded data."""
from pathlib import Path
import os, tempfile, time
from app import store, island
from app.island_life import importer, facade
from app.island_world import config as cfg, scheduler, simulation, store as ws, initialize
from app.island_world import facades

def run():
    store.init_db()
    island.initialize()
    initialize()
    assert not facades.probe()["substitutes"]
    source = os.getenv("MORI_R12_CORPUS_DIR")
    if source:
        base = Path(source)
        res = importer.import_all(manifest_path=base/"manifest.json", src_dir=base/"原稿",
                                  nodes_path=base/"居民节点草案.json", revision="v1")
        assert res["ok"] and res["books"] == 16
        print("books", {k:v for k,v in facade.init_status().items() if isinstance(v,int)})
    wid = cfg.world_id_of("probe")
    ws.initialize_world(wid,"06","14",None,cfg.at_iso())
    day=cfg.day_of()
    def live():
        return scheduler.run_day(wid,"live",day)
    one=live()
    print("first day",one["data"]["created"],"errors",one["data"]["errors"][:1])
    assert one["data"]["created"]>0 and not one["data"]["errors"]
    assert live()["data"]["created"]==0
    def inspect(branch):
        with ws.db() as db:
            def count(name):
                return db.execute(f"SELECT count(*) FROM r12_{name} WHERE world_id=? AND branch_id=?",(wid,branch)).fetchone()[0]
            total, entries, memories=map(count,["world_events","world_diaries","life_memory"])
            actors=db.execute("SELECT count(distinct resident_id) FROM r12_world_diaries WHERE world_id=? AND branch_id=?",(wid,branch)).fetchone()[0]
            maximum=db.execute("SELECT max(used) FROM r12_world_quota WHERE world_id=? AND branch_id=?",(wid,branch)).fetchone()[0] or 0
            assert maximum<=32 and entries==memories and entries>=total*2
            return total,entries,memories,actors,maximum
    before=inspect("live")
    print("events, diaries, memories, residents, daily max",before)
    for days in [7,30,365]:
        t=time.perf_counter()
        rec=simulation.create(wid,days,'local',12000)["data"]
        for step in range(0,days,10):
            if step:
                assert simulation.set_status(wid,rec["id"],"resumed")["ok"]
            result=simulation.advance(wid,rec["id"],steps=10)
            if step%50==0: print("progress",result["data"]["completed_days"],flush=True)
        assert result["ok"] and result["data"]["completed_days"]==days
        x=inspect(rec["branch_id"])
        print(days,"days",x,"runtime",round(time.perf_counter()-t,2),flush=True)
        assert x[0]==result["data"]["event_count"] and 0<x[0]<=days*32
        assert simulation.cleanup(wid,rec["id"])["ok"]
        assert inspect(rec["branch_id"])[0:3]==(0,0,0) and before==inspect("live")
    print("PASS local branch isolation / cleanup")

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["MORI_DB_PATH"]=str(Path(tmp)/"drill.sqlite3")
        run()
