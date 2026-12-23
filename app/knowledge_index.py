"""Enable the document index in the current schema after installing pgvector."""
from app.db import database_engine

def provision(conn):
    conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    conn.exec_driver_sql("""CREATE TABLE IF NOT EXISTS kb_chunk (
        restaurant_id integer NOT NULL, document_id bigint NOT NULL, ordinal integer NOT NULL,
        section integer NOT NULL, passage text NOT NULL, embedding public.vector(768) NOT NULL,
        PRIMARY KEY(restaurant_id,document_id,ordinal),
        FOREIGN KEY(restaurant_id,document_id) REFERENCES kb_document(restaurant_id,id) ON DELETE CASCADE)""")
    # The same row-level security as the other restaurant tables (migration 0011), once that migration has run.
    if conn.exec_driver_sql("""SELECT to_regproc('latelier_restaurant') IS NOT NULL
            AND NOT EXISTS (SELECT FROM pg_policy WHERE polrelid = 'kb_chunk'::regclass)""").scalar_one():
        conn.exec_driver_sql("ALTER TABLE kb_chunk ENABLE ROW LEVEL SECURITY")
        conn.exec_driver_sql("""CREATE POLICY restaurant_isolation ON kb_chunk
            USING (restaurant_id = latelier_restaurant()) WITH CHECK (restaurant_id = latelier_restaurant())""")

if __name__ == "__main__":
    with database_engine().begin() as connection:
        provision(connection)
