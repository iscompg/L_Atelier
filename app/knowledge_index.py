"""Enable the document index in the current schema after installing pgvector."""
from app.db import database_engine

def provision(conn):
    conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS kb_chunk (
        restaurant_id integer NOT NULL, document_id bigint NOT NULL, ordinal integer NOT NULL,
        section integer NOT NULL, passage text NOT NULL, embedding public.vector(768) NOT NULL,
        PRIMARY KEY(restaurant_id,document_id,ordinal),
        FOREIGN KEY(restaurant_id,document_id) REFERENCES kb_document(restaurant_id,id) ON DELETE CASCADE)""")

if __name__ == "__main__":
    with database_engine().begin() as connection:
        provision(connection)
