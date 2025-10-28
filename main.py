from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from database import get_engine
from migration import (
    compare_schemas,
    generate_migration_sql,
    generate_alter_table_add_column_sql,
    generate_alter_table_drop_column_sql,
    generate_alter_table_alter_column_sql,
)

app = FastAPI()

templates = Jinja2Templates(directory="templates")

# Store engines in a global dictionary to reuse them across requests
# This is a simplification for this example. In a real application, you might manage this differently.
global_engines = {}

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/migrate")
async def migrate(
    request: Request,
    source_db_type: str = Form(...),
    source_user: str = Form(...),
    source_password: str = Form(...),
    source_host: str = Form(...),
    source_port: str = Form(...),
    source_db_name: str = Form(...),
    target_db_type: str = Form(...),
    target_user: str = Form(...),
    target_password: str = Form(...),
    target_host: str = Form(...),
    target_port: str = Form(...),
    target_db_name: str = Form(...),
):
    source_engine = get_engine(source_db_type, source_user, source_password, source_host, source_port, source_db_name)
    target_engine = get_engine(target_db_type, target_user, target_password, target_host, target_port, target_db_name)

    global_engines["source"] = source_engine
    global_engines["target"] = target_engine

    diff = compare_schemas(source_engine, target_engine)

    return templates.TemplateResponse("results.html", {
        "request": request,
        "new_tables": diff["new_tables"],
        "missing_tables": diff["missing_tables"],
        "changed_tables": diff["changed_tables"],
    })

@app.post("/generate-migration", response_class=PlainTextResponse)
async def generate_migration(request: Request):
    form_data = await request.form()
    sql_script = ""

    source_engine = global_engines.get("source")
    target_engine = global_engines.get("target")

    if not source_engine or not target_engine:
        return "Error: Database connection details not found. Please go back and resubmit the form."

    # Generate CREATE TABLE statements for new tables
    for table in form_data.getlist("new_tables"):
        sql_script += generate_migration_sql(table, source_engine)

    # For changed tables, generate ALTER statements
    diff = compare_schemas(source_engine, target_engine)
    for table_name in form_data.getlist("changed_tables"):
        table_diff = diff["changed_tables"].get(table_name, {})

        # Add new columns
        for col_name in form_data.getlist(f"{table_name}_new_columns"):
            col_def = next((c for c in table_diff.get("new_columns", []) if c['name'] == col_name), None)
            if col_def:
                sql_script += generate_alter_table_add_column_sql(table_name, col_def)

        # Drop missing columns
        for col_name in form_data.getlist(f"{table_name}_missing_columns"):
            col_def = next((c for c in table_diff.get("missing_columns", []) if c['name'] == col_name), None)
            if col_def:
                sql_script += generate_alter_table_drop_column_sql(table_name, col_def)

        # Alter changed columns
        for col_name in form_data.getlist(f"{table_name}_changed_columns"):
            col_change = next((c for c in table_diff.get("changed_columns", []) if c['column_name'] == col_name), None)
            if col_change:
                sql_script += generate_alter_table_alter_column_sql(table_name, col_name, col_change['source_type'], col_change['target_type'])

    if not sql_script:
        sql_script = "-- No changes detected or selected."

    return templates.TemplateResponse("migration_script.html", {
        "request": request,
        "sql_script": sql_script
    })

@app.post("/execute-migration")
async def execute_migration(request: Request):
    form_data = await request.form()
    sql_script = form_data.get("sql_script")

    target_engine = global_engines.get("target")

    if not target_engine:
        return PlainTextResponse("Error: Target database connection not found.", status_code=500)

    try:
        with target_engine.connect() as connection:
            connection.execute(text(sql_script))
        return PlainTextResponse("Migration executed successfully!")
    except Exception as e:
        return PlainTextResponse(f"Error executing migration: {e}", status_code=500)