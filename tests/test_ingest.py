import pytest

from app.ingest import RAW, load_recipes, load_sales


def test_source_reconciliation(db_engine):
    for _ in range(2):
        with db_engine.begin() as conn:
            assert load_sales(conn) == (1000, 275230)
            if (RAW / "indian_food.csv").exists():  # not redistributed, see data/README.md
                assert load_recipes(conn)[0] == 255
            assert conn.exec_driver_sql(
                "SELECT count(*) FROM balaji_sales WHERE transaction_type IS NULL"
            ).scalar_one() == 107
            assert conn.exec_driver_sql("SELECT count(*) FROM orders").scalar_one() == 4
    with pytest.raises(ValueError, match="balaji_items"):
        with db_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE balaji_items SET item_type='changed' WHERE name='Frankie'")
            load_sales(conn)
