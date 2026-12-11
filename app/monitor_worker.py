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
        config=conn.exec_driver_sql("""SELECT c.* FROM monitor_config c WHERE enabled AND next_run<=clock_timestamp()
            AND EXISTS(SELECT FROM restaurant_memberships m WHERE m.restaurant_id=c.restaurant_id
                AND m.user_id=c.granted_by AND m.role IN ('owner','manager'))
            ORDER BY next_run,restaurant_id LIMIT 1 FOR UPDATE OF c SKIP LOCKED""").mappings().first()
        if not config:
            return False
        rid=config["restaurant_id"]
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
