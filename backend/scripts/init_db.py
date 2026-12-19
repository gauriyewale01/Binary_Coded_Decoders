from app.db import ensure_schema

if __name__ == "__main__":
    ensure_schema()
    print("AEGIS PostgreSQL tables are ready.")
