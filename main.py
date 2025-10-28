import os
import sys
import yaml
from pathlib import Path
from fastapi import FastAPI, Form, Request, APIRouter
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv
import pyodbc
from fastapi.staticfiles import StaticFiles

from pyway.settings import Settings
from pyway.info import Info
from pyway.migrate import Migrate
from pyway.validate import Validate
from pyway.configfile import ConfigFile

from compare_schemas import compare_schemas
from extract_schema import extract_schema

load_dotenv()

app = FastAPI()

app.mount("/static", StaticFiles(directory="templates/static"), name="static")

migration_router = APIRouter()
templates = Jinja2Templates(directory="templates")

# Global variables to store comparison data
comparison_data = {}
last_comparison_schemas = {}

# This endpoint remains on the root of the app
@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {
        "request": request,
        "source_host": os.getenv("SOURCE_HOST", ""),
        "source_port": os.getenv("SOURCE_PORT", ""),
        "source_user": os.getenv("SOURCE_USER", ""),
        "source_password": os.getenv("SOURCE_PASSWORD", ""),
        "source_db": os.getenv("SOURCE_DB", ""),
        "source_schema": os.getenv("SOURCE_SCHEMA", "public"),
        "target_host": os.getenv("TARGET_HOST", ""),
        "target_port": os.getenv("TARGET_PORT", ""),
        "target_user": os.getenv("TARGET_USER", ""),
        "target_password": os.getenv("TARGET_PASSWORD", ""),
        "target_db": os.getenv("TARGET_DB", ""),
        "target_schema": os.getenv("TARGET_SCHEMA", "public"),
    })

# All other endpoints are moved to the migration_router
@migration_router.post("/compare", response_class=HTMLResponse)
async def compare_databases(request: Request):
    global comparison_data, last_comparison_schemas
    source_conn_details = comparison_data.get("source")
    target_conn_details = comparison_data.get("target")

    if not source_conn_details or not target_conn_details:
        return HTMLResponse(content="<p>Please connect to both source and target databases first.</p>")

    source_schema_data = extract_schema(**source_conn_details['conn_details'], schema=source_conn_details['schema'])
    target_schema_data = extract_schema(**target_conn_details['conn_details'], schema=target_conn_details['schema'])

    last_comparison_schemas = {
        "source": source_schema_data,
        "target": target_schema_data
    }

    diff = compare_schemas(source_schema_data.get('tables', {}), target_schema_data.get('tables', {}))
    comparison_data["diff"] = diff

    return templates.TemplateResponse("results.html", {
        "request": request,
        "new_tables": diff["new_tables"],
        "missing_tables": diff["missing_tables"],
        "changed_tables": diff["changed_tables"],
        "table_differences": diff["changed_tables"]
    })

@app.post("/get-schema-objects", response_class=HTMLResponse)
async def get_schema_objects(
    request: Request,
    db_type: str = Form(...),
    host: str = Form(...),
    port: str = Form(...),
    user: str = Form(...),
    password: str = Form(...),
    db_name: str = Form(...),
    schema: str = Form(...),
    db_source: str = Form(...),  # 'source' or 'target'
):
    global comparison_data
    conn_details = {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "dbname": db_name,
    }

    # Close existing connection if any
    if db_source in comparison_data and comparison_data[db_source].get('conn'):
        try:
            comparison_data[db_source]['conn'].close()
        except Exception:
            pass  # Ignore errors on closing

    try:
        if db_type == 'postgresql':
            conn = psycopg2.connect(**conn_details)
        elif db_type == 'sqlserver':
            conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={host},{port};DATABASE={db_name};UID={user};PWD={password}'
            conn = pyodbc.connect(conn_str, autocommit=False)
        else:
            return HTMLResponse(content=f"<p>Unsupported database type: {db_type}</p>", status_code=400)

        comparison_data[db_source] = {
            'conn': conn,
            'conn_details': conn_details,
            'db_type': db_type,
            'schema': schema
        }
        
        schema_data = extract_schema(host, port, user, password, db_name, schema)
        schema_html = templates.TemplateResponse("schema_objects.html", {
            "request": request, 
            "schema_data": schema_data,
            "views": schema_data.get('views', {}),
            "functions": schema_data.get('functions', {})
        }).body.decode("utf-8")
        return {"html": schema_html, "schemas": schema_data.get('schemas', [])}
    except Exception as e:
        return JSONResponse(content={"error": f"Error connecting to the database: {e}"}, status_code=500)


@migration_router.post("/query")
async def query_database(
    request: Request,
    db_source: str = Form(...),
    sql_query: str = Form(...),
    schema: str = Form(...)
):
    if db_source not in comparison_data or 'conn' not in comparison_data[db_source]:
        return HTMLResponse(content="<div class='bg-red-100 border border-red-400 text-red-700 px-4 py-3 rounded relative' role='alert'><strong class='font-bold'>Error:</strong><span class='block sm:inline'> Database connection not established. Please connect to the database first.</span></div>", status_code=400)

    conn = comparison_data[db_source]['conn']
    db_type = comparison_data[db_source]['db_type']

    try:
        cursor = conn.cursor()
        if db_type == 'postgresql':
            cursor.execute(f"SET search_path TO {schema}")
        
        cursor.execute(sql_query)
        
        # For SELECT statements, fetch results
        if cursor.description:
            columns = [desc[0] for desc in cursor.description]
            results = cursor.fetchall()
        else: # For non-SELECT statements (INSERT, UPDATE, DELETE, etc.)
            columns = []
            results = []
            try:
                # For some drivers/DBs, rowcount is not reliable for non-SELECT
                status_message = f"Query executed successfully. {cursor.rowcount} rows affected."
                columns = ["status"]
                results = [[status_message]]
            except Exception:
                # If rowcount is not available, just show a success message
                columns = ["status"]
                results = [["Query executed successfully."]]


        # DO NOT close the connection here to maintain the transaction
        # conn.close() 

        return format_query_results_as_datatable(columns, results)

    except Exception as e:
        # In case of an error, we should probably rollback the transaction
        return templates.TemplateResponse("query_results.html", {"request": request, "columns": columns, "results": results})

def format_query_results_as_datatable(columns, results):
    """Formats query results for use with DataTables."""
    return {
        "columns": [{"title": col} for col in columns],
        "data": results
    }

@app.post("/migrations/commit")
async def commit_transaction(request: Request, db_source: str = Form(...)):
    if db_source not in comparison_data or 'conn' not in comparison_data[db_source]:
        return HTMLResponse(content="<p>Database not connected.</p>", status_code=400)
    
    conn = comparison_data[db_source]['conn']
    try:
        conn.commit()
        return HTMLResponse(content="<p>Commit successful.</p>")
    except Exception as e:
        return HTMLResponse(content=f"<p>Error during commit: {e}</p>", status_code=500)

@migration_router.post("/rollback")
async def rollback_transaction(request: Request, db_source: str = Form(...)):
    if db_source not in comparison_data or 'conn' not in comparison_data[db_source]:
        return HTMLResponse(content="<p>Database not connected.</p>", status_code=400)
    
    conn = comparison_data[db_source]['conn']
    try:
        conn.rollback()
        return HTMLResponse(content="<p>Rollback successful.</p>")
    except Exception as e:
        return HTMLResponse(content=f"<p>Error during rollback: {e}</p>", status_code=500)


@migration_router.post("/generate-migration")
async def generate_migration(request: Request):
    form_data = await request.form()
    selected_tables = form_data.getlist("selected_tables")
    migration_name = form_data.get("migration_name", "new_migration")

    new_tables = [item.split(":")[1] for item in selected_tables if item.startswith("new:")]
    missing_tables = [item.split(":")[1] for item in selected_tables if item.startswith("missing:")]
    changed_tables = [item.split(":")[1] for item in selected_tables if item.startswith("changed:")]

    source_schema = last_comparison_schemas.get("source", {}).get("tables", {})
    target_schema = last_comparison_schemas.get("target", {}).get("tables", {})

    migration_script = ""

    # Generate CREATE TABLE statements for new tables
    for table_name in new_tables:
        if table_name in source_schema:
            table_info = source_schema[table_name]
            columns = table_info["columns"]
            columns_sql = ", ".join([f'{col["name"]} {col["type"]}' for col in columns])
            migration_script += f"CREATE TABLE {table_name} ({columns_sql});\n\n"

    # Generate DROP TABLE statements for missing tables
    for table_name in missing_tables:
        migration_script += f"DROP TABLE {table_name};\n\n"

    # For changed tables, generate ALTER TABLE statements
    for table_name in changed_tables:
        if table_name in source_schema and table_name in target_schema:
            source_table = source_schema[table_name]
            target_table = target_schema[table_name]
            
            source_columns = {col['name']: col for col in source_table['columns']}
            target_columns = {col['name']: col for col in target_table['columns']}

            # Find new columns
            for col_name, col_info in source_columns.items():
                if col_name not in target_columns:
                    migration_script += f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_info['type']};\n"

            # Find dropped columns
            for col_name in target_columns:
                if col_name not in source_columns:
                    migration_script += f"ALTER TABLE {table_name} DROP COLUMN {col_name};\n"
            
            # Find changed columns
            for col_name, source_col_info in source_columns.items():
                if col_name in target_columns:
                    target_col_info = target_columns[col_name]
                    if source_col_info['type'] != target_col_info['type']:
                        migration_script += f"ALTER TABLE {table_name} ALTER COLUMN {col_name} TYPE {source_col_info['type']};\n"

            migration_script += "\n"


    # Get the next migration version
    migration_dir = Path("migrations")
    existing_migrations = list(migration_dir.glob("V*_*.sql"))
    last_version = 0
    if existing_migrations:
        last_version = max([int(f.name.split("__")[0][1:].split("_")[0]) for f in existing_migrations])
    
    next_version = last_version + 1
    
    # Create the new migration file
    migration_file_name = f"V{next_version}_0__{migration_name}.sql"
    migration_file_path = migration_dir / migration_file_name

    with open(migration_file_path, "w") as f:
        f.write(migration_script)

    return templates.TemplateResponse("migration_generated.html", {
        "request": request,
        "migration_file_name": migration_file_name,
        "migration_script": migration_script
    })

@migration_router.post("/test-setup-schemas")
async def test_setup_schemas():
    global last_comparison_schemas
    last_comparison_schemas = {
        "source": {
            "tables": {
                "new_table": {
                    "columns": [
                        {"name": "id", "type": "integer"},
                        {"name": "name", "type": "character varying"}
                    ]
                }
            }
        },
        "target": {
            "tables": {}
        }
    }
    return {"status": "ok"}

@migration_router.post("/info")
async def migration_info():
    try:
        with open('.pyway.conf', "r", encoding='utf-8') as ymlfile:
            cfg = yaml.load(ymlfile, Loader=yaml.FullLoader)

        config = ConfigFile()
        for c in cfg:
            if isinstance(cfg[c], str):
                cfg[c] = os.path.expandvars(cfg[c])
            setattr(config, c, cfg[c])

        print(f"Database type: {config.database_type}")
        tbl = Info(config).run()
        return str(tbl)
    except Exception as e:
        return f"Error executing pyway command: {e}"


def run_pyway_command(command: str):
    try:
        with open('.pyway.conf', "r", encoding='utf-8') as ymlfile:
            cfg = yaml.load(ymlfile, Loader=yaml.FullLoader)

        config = ConfigFile()
        for c in cfg:
            if isinstance(cfg[c], str):
                cfg[c] = os.path.expandvars(cfg[c])
            setattr(config, c, cfg[c])

        if command == 'validate':
            result = Validate(config).run()
        elif command == 'migrate':
            result = Migrate(config).run()
        else:
            return f"Unknown command: {command}"

        return str(result)
    except Exception as e:
        return f"Error executing pyway command: {e}"

@migration_router.post("/validate")
async def migration_validate():
    return run_pyway_command('validate')

@migration_router.post("/migrate")
async def migration_migrate():
    return run_pyway_command('migrate')

@migration_router.post("/execute-migration")
async def execute_migration(request: Request, sql_script: str = Form(...)):
    target_db = comparison_data.get("target")
    if not target_db:
        return HTMLResponse(content="<h1>Target database connection details not found.</h1>")

    try:
        conn = psycopg2.connect(**target_db)
        cursor = conn.cursor()
        cursor.execute(sql_script)
        conn.commit()
        cursor.close()
        conn.close()
        return HTMLResponse(content="<h1 class='text-2xl font-bold text-green-500'>Migration executed successfully!</h1>")
    except Exception as e:
        return HTMLResponse(content=f"<h1 class='text-2xl font-bold text-red-500'>Error executing migration:</h1><p>{e}</p>")

app.include_router(migration_router, prefix="/migrations")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)