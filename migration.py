from sqlalchemy import inspect, text

def compare_schemas(source_engine, target_engine):
    """Compares the schemas of two databases and returns the differences."""
    source_inspector = inspect(source_engine)
    target_inspector = inspect(target_engine)

    source_tables = set(source_inspector.get_table_names())
    target_tables = set(target_inspector.get_table_names())

    new_tables = source_tables - target_tables
    missing_tables = target_tables - source_tables

    # Detailed comparison for existing tables
    changed_tables = {}
    for table_name in source_tables.intersection(target_tables):
        source_columns = {col['name']: col for col in source_inspector.get_columns(table_name)}
        target_columns = {col['name']: col for col in target_inspector.get_columns(table_name)}

        column_diff = {
            "new_columns": [],
            "missing_columns": [],
            "changed_columns": []
        }

        # Check for new columns in source
        for col_name, col_def in source_columns.items():
            if col_name not in target_columns:
                column_diff["new_columns"].append(col_def)

        # Check for missing columns in target
        for col_name, col_def in target_columns.items():
            if col_name not in source_columns:
                column_diff["missing_columns"].append(col_def)

        # Check for changed columns
        for col_name, source_col_def in source_columns.items():
            if col_name in target_columns:
                target_col_def = target_columns[col_name]
                # Simplified comparison for now: just check type. More attributes can be added.
                if str(source_col_def['type']) != str(target_col_def['type']):
                    column_diff["changed_columns"].append({
                        "column_name": col_name,
                        "source_type": str(source_col_def['type']),
                        "target_type": str(target_col_def['type'])
                    })
        
        if any(column_diff.values()):
            changed_tables[table_name] = column_diff

    return {
        "new_tables": list(new_tables),
        "missing_tables": list(missing_tables),
        "changed_tables": changed_tables
    }

def generate_migration_sql(table_name, engine):
    """Generates the CREATE TABLE SQL for a given table."""
    # This is a simplified implementation. A more robust solution would use
    # SQLAlchemy's schema reflection capabilities to generate the full DDL.
    inspector = inspect(engine)
    columns = inspector.get_columns(table_name)
    column_defs = []
    for col in columns:
        column_defs.append(f"{col['name']} {col['type']}") # Simplified type representation
    
    # Get primary key constraints
    pk_constraints = inspector.get_pk_constraint(table_name)
    pk_columns = pk_constraints.get('constrained_columns', [])
    if pk_columns:
        column_defs.append(f"PRIMARY KEY ({', '.join(pk_columns)})")

    # Get foreign key constraints
    fk_constraints = inspector.get_foreign_keys(table_name)
    for fk in fk_constraints:
        local_cols = ', '.join(fk['constrained_columns'])
        referred_cols = ', '.join(fk['referred_columns'])
        column_defs.append(f"FOREIGN KEY ({local_cols}) REFERENCES {fk['referred_table']} ({referred_cols})")

    defs_str = ',\n    '.join(column_defs)
    return f"CREATE TABLE {table_name} (\n    {defs_str}\n);\n"

def generate_alter_table_add_column_sql(table_name, column_def):
    """Generates ALTER TABLE ADD COLUMN SQL."""
    return f"ALTER TABLE {table_name} ADD COLUMN {column_def['name']} {column_def['type']};\n"

def generate_alter_table_drop_column_sql(table_name, column_def):
    """Generates ALTER TABLE DROP COLUMN SQL."""
    return f"ALTER TABLE {table_name} DROP COLUMN {column_def['name']};\n"

def generate_alter_table_alter_column_sql(table_name, column_name, source_type, target_type):
    """Generates ALTER TABLE ALTER COLUMN TYPE SQL. Note: This is highly database specific."""
    # This is a placeholder. Actual implementation would need to be database-specific.
    return f"ALTER TABLE {table_name} ALTER COLUMN {column_name} TYPE {source_type}; -- Changed from {target_type}\n"