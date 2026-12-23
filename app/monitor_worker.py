"""Standalone cooperative worker. Multiple workers share tenant locks and schedules."""
import argparse
import logging
import signal
from threading import Event
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from app.db import database_engine
from app.monitor import audit, scan

def tick(engine):
    with engine.begin() as conn:
        # Row-level security hides every restaurant until one is selected, so the next due restaurant comes from a
        # function that runs as the table owner, returns only its id and keeps its schedule row locked (migration 0011).
        rid=conn.exec_driver_sql("SELECT latelier_claim_due_monitor()").scalar()
        if rid is None:
            return False
        conn.exec_driver_sql("SELECT set_config('arora.restaurant_id',%s,true)",(str(rid),))
        config=conn.exec_driver_sql("SELECT * FROM monitor_config WHERE restaurant_id=%s",(rid,)).mappings().one()
        try:
            with conn.begin_nested():
                scan(engine,conn,config)
        except (HTTPException,SQLAlchemyError) as exc:
            audit(conn,rid,None,"scan_failed",error=type(exc).__name__)
        conn.exec_driver_sql("UPDATE monitor_config SET next_run=clock_timestamp()+interval_seconds*interval '1 second' WHERE restaurant_id=%s",(rid,))
        return True

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--once",action="store_true",help="Process at most one due restaurant and exit")
    parser.add_argument("--poll-seconds",type=int,default=5,choices=range(1,61),metavar="1..60")
    args=parser.parse_args()
    stop=Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    engine=database_engine()
    try:
        while not stop.is_set():
            try:
                worked=tick(engine)
            except SQLAlchemyError:
                if args.once:
                    raise
                logging.error("Monitoring database unavailable; retrying after poll interval.")
                worked=False
            if args.once:
                return
            if not worked:
                stop.wait(args.poll_seconds)
    finally:
        engine.dispose()

if __name__=="__main__":
    main()
