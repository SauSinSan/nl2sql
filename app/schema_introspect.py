from sqlalchemy import inspect
from sqlalchemy.engine import Engine

def extract_schema_info(engine: Engine) -> dict:
    insp = inspect(engine)
    schema_info: dict = {}

    for table in insp.get_table_names():
        table_l = table.lower()

        info = {
            "columns": {},
            "primary_key": [c.lower() for c in insp.get_pk_constraint(table).get('constrained_columns', [])],
            "foreign_keys": [],
            "indexes": []
        }

        # columns
        for col in insp.get_columns(table):
            col_l = col["name"].lower()
            info["columns"][col_l] = {
                "type": str(col["type"]),
                "nullable": col.get("nullable", True),
            }

        # foreign keys
        for fk in insp.get_foreign_keys(table):
            info["foreign_keys"].append({
                "referred_table": fk["referred_table"].lower(),
                "referred_columns": [c.lower() for c in fk["referred_columns"]],
                "constrained_columns": [c.lower() for c in fk["constrained_columns"]],
            })

        # indexes
        for idx in insp.get_indexes(table):
            info["indexes"].append({
                "name": idx["name"],
                "columns": [c.lower() for c in idx["column_names"]],
                "unique": idx["unique"],
            })

        schema_info[table_l] = info

    return schema_info
