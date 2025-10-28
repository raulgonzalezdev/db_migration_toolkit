import os
import time
import psycopg2
from psycopg2 import sql

# --- Configuration ---
PGHOST = os.environ.get("PGHOST", "haproxy")
PGPORT = os.environ.get("PGPORT", "5000")
PGUSER = os.environ.get("PGUSER", "postgres")
PG_SUPER_PASS = os.environ.get("PG_SUPER_PASS", "postgres_super_pass")
APP_DB_NAME = os.environ.get("APP_DB_NAME", "sasdatqbox")
APP_DB_USER = os.environ.get("APP_DB_USER", "sas_user")
APP_DB_PASSWORD = os.environ.get("APP_DB_PASSWORD", "ML!gsx90l02")

SQL_DIR = Path("/sql")

def wait_for_pg(host, port, user, password, tries=30):
    """Waits for the PostgreSQL server to be ready."""
    print(f"[db-bootstrap] Waiting for Postgres at {host}:{port} as {user}...")
    for i in range(tries):
        try:
            with psycopg2.connect(host=host, port=port, user=user, password=password, connect_timeout=2) as conn:
                print(f"[db-bootstrap] Postgres is ready at {host}:{port}.")
                return True
        except psycopg2.OperationalError:
            time.sleep(2)
    return False

def execute_sql(conn, query, params=None):
    """Executes a given SQL query."""
    with conn.cursor() as cursor:
        cursor.execute(query, params)

def execute_sql_file(conn, filepath):
    """Executes an SQL script from a file."""
    with open(filepath, "r", encoding="utf-8") as f:
        execute_sql(conn, f.read())

def main():
    """Main function to bootstrap the database."""
    # --- Wait for PostgreSQL ---
    if not wait_for_pg(PGHOST, PGPORT, PGUSER, PG_SUPER_PASS, tries=20):
        print("[db-bootstrap] HAProxy did not respond in time; trying Patroni master directly...")
        if not wait_for_pg("patroni-master", "5432", PGUSER, PG_SUPER_PASS, tries=30):
            print("[db-bootstrap] ERROR: Could not reach Postgres via HAProxy or directly.", file=sys.stderr)
            sys.exit(1)

    # --- Connect to PostgreSQL ---
    conn_args = {"host": PGHOST, "port": PGPORT, "user": PGUSER, "password": PG_SUPER_PASS}
    with psycopg2.connect(**conn_args) as conn:
        conn.autocommit = True

        # --- Ensure Database Exists ---
        print(f"[db-bootstrap] Ensuring database {APP_DB_NAME} exists...")
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (APP_DB_NAME,))
            if not cursor.fetchone():
                execute_sql(conn, sql.SQL("CREATE DATABASE {}").format(sql.Identifier(APP_DB_NAME)))
                print("[db-bootstrap] Database created.")
            else:
                print("[db-bootstrap] Database already exists.")

    # --- Connect to the App Database ---
    with psycopg2.connect(**conn_args, dbname=APP_DB_NAME) as conn:
        conn.autocommit = True

        # --- Ensure Role Exists ---
        print(f"[db-bootstrap] Ensuring role {APP_DB_USER} exists...")
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_DB_USER,))
            if not cursor.fetchone():
                create_role_sql = sql.SQL("CREATE ROLE {} LOGIN PASSWORD %s").format(sql.Identifier(APP_DB_USER))
                execute_sql(conn, create_role_sql, (APP_DB_PASSWORD,))
                print("[db-bootstrap] Role created.")
            else:
                print("[db-bootstrap] Role already exists.")

        # --- Run SQL Scripts ---
        print("[db-bootstrap] Creating schema/tables if missing...")
        execute_sql_file(conn, SQL_DIR / "create_pos_schema_and_tables.sql")

        print("[db-bootstrap] Applying GRANTs and Debezium publication...")
        execute_sql_file(conn, SQL_DIR / "bootstrap_grants_and_publication.sql")

    print("[db-bootstrap] Completed.")

if __name__ == "__main__":
    main()