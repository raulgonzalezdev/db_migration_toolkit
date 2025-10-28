import os
import re
import hashlib
import tempfile
import shutil
from pathlib import Path
from datetime import datetime

# --- Configuration ---
SCHEMA = "pos"
MIG_DIR = Path("src/main/resources/db/migration")
SRC_DEV = Path("src/main/resources/db/dev")
SRC_PRO = Path("src/main/resources/db/pro")
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"

# --- Helper Functions ---

def get_version_from_file(file_path):
    """Extracts version from a Flyway migration filename."""
    match = re.search(r"V(\d+)", Path(file_path).name)
    return int(match.group(1)) if match else 0

def get_latest_prod_version():
    """Finds the latest Flyway migration version in the production source."""
    prod_versions = [get_version_from_file(f) for f in MIG_DIR.glob("V*__*.sql")]
    return max(prod_versions) if prod_versions else 0

def get_new_version(last_version):
    """Generates a new timestamp-based version."""
    return datetime.now().strftime("%Y%m%d%H%M%S")

def hash_file(path):
    """Computes the SHA256 hash of a file's content."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            h.update(chunk)
    return h.hexdigest()

def normalize_sql(content):
    """Normalizes SQL content for consistent comparison."""
    content = content.strip()
    content = re.sub(r"\\s+", " ", content)
    content = content.replace("IF NOT EXISTS", "")
    return content

def write_migration(category, content):
    """Writes content to a new Flyway migration file if content exists."""
    if not content.strip():
        return

    last_version = get_latest_prod_version()
    new_version = get_new_version(last_version)
    
    # Ensure MIG_DIR exists
    MIG_DIR.mkdir(parents=True, exist_ok=True)

    filename = f"V{new_version}__{category}.sql"
    filepath = MIG_DIR / filename

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(f"-- Flyway migration for: {category}\\n")
        f.write(content)
    print(f"Generated migration: {filepath}")

def get_sql_files(path):
    """Recursively finds all .sql files in a directory."""
    return list(Path(path).rglob("*.sql"))

def read_file_content(path):
    """Reads the entire content of a file."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""

def get_object_definitions(src_path, object_type, pattern):
    """Extracts specific object definitions from SQL files."""
    definitions = set()
    for f in get_sql_files(src_path / object_type):
        content = read_file_content(f)
        matches = re.findall(pattern, content, re.IGNORECASE | re.MULTILINE)
        for match in matches:
            definitions.add(normalize_sql(match))
    return definitions

# --- Main Logic ---

def compare_schemas(src_dev_path, src_pro_path):
    """Compares two database schemas and returns the differences."""
    diff = {
        "new_tables": [],
        "missing_tables": [],
        "changed_tables": {}
    }

    dev_tables = {p.stem: p for p in get_sql_files(src_dev_path / "TABLES")}
    pro_tables = {p.stem: p for p in get_sql_files(src_pro_path / "TABLES")}

    new_table_names = set(dev_tables.keys()) - set(pro_tables.keys())
    diff["new_tables"] = list(new_table_names)

    missing_table_names = set(pro_tables.keys()) - set(dev_tables.keys())
    diff["missing_tables"] = list(missing_table_names)

    common_tables = set(dev_tables.keys()) & set(pro_tables.keys())
    for table_name in common_tables:
        dev_content = read_file_content(dev_tables[table_name])
        pro_content = read_file_content(pro_tables[table_name])

        dev_cols = {m[0]: m[1] for m in re.findall(r"^\s*([\w_]+)\s+(.*?),?$", dev_content, re.MULTILINE)}
        pro_cols = {m[0]: m[1] for m in re.findall(r"^\s*([\w_]+)\s+(.*?),?$", pro_content, re.MULTILINE)}

        new_cols = set(dev_cols.keys()) - set(pro_cols.keys())
        missing_cols = set(pro_cols.keys()) - set(dev_cols.keys())
        changed_cols = {
            col for col in set(dev_cols.keys()) & set(pro_cols.keys())
            if normalize_sql(dev_cols[col]) != normalize_sql(pro_cols[col])
        }

        if new_cols or missing_cols or changed_cols:
            diff["changed_tables"][table_name] = {
                "new_columns": [{"name": col, "type": dev_cols[col]} for col in new_cols],
                "missing_columns": [{"name": col, "type": pro_cols[col]} for col in missing_cols],
                "changed_columns": [
                    {
                        "column_name": col,
                        "source_type": dev_cols[col],
                        "target_type": pro_cols[col]
                    } for col in changed_cols
                ]
            }

    return diff

def main():
    """Main function to generate differential migration script."""
    diff = compare_schemas(SRC_DEV, SRC_PRO)

    # Temporary files for collecting SQL statements
    tables_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    constraints_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    indexes_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    views_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    routines_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    types_create_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    types_alter_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")
    col_types_tmp = tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".sql")

    # --- 1. Compare Tables and Columns ---
    dev_tables = {p.stem: p for p in get_sql_files(SRC_DEV / "TABLES")}
    for table_name in diff["new_tables"]:
        content = read_file_content(dev_tables[table_name])
        tables_tmp.write(content + "\n;")

    for table_name, changes in diff["changed_tables"].items():
        for col in changes["new_columns"]:
            tables_tmp.write(f"ALTER TABLE {SCHEMA}.{table_name} ADD COLUMN {col['name']} {col['type']};\n")
        for col in changes["changed_columns"]:
            col_types_tmp.write(f"ALTER TABLE {SCHEMA}.{table_name} ALTER COLUMN {col['column_name']} TYPE {col['source_type']} USING {col['column_name']}::{col['source_type']};\n")

    # --- 2. Compare Constraints ---
    dev_constraints = get_object_definitions(SRC_DEV, "TABLES", r"ALTER TABLE .*?;")
    pro_constraints = get_object_definitions(SRC_PRO, "TABLES", r"ALTER TABLE .*?;")
    new_constraints = dev_constraints - pro_constraints
    for const in sorted(list(new_constraints), key=lambda x: ("PRIMARY KEY" not in x, "UNIQUE" not in x)):
        constraints_tmp.write(const + "\n")

    # --- 3. Compare Indexes ---
    dev_indexes = get_object_definitions(SRC_DEV, "TABLES", r"CREATE (UNIQUE )?INDEX.*?;")
    pro_indexes = get_object_definitions(SRC_PRO, "TABLES", r"CREATE (UNIQUE )?INDEX.*?;")
    new_indexes = dev_indexes - pro_indexes
    for index in new_indexes:
        idempotent_index = re.sub(r"CREATE (UNIQUE )?INDEX", r"CREATE \1INDEX IF NOT EXISTS", index, flags=re.IGNORECASE)
        indexes_tmp.write(idempotent_index + "\n")

    # --- 4. Compare Views, Functions, Procedures ---
    for obj_type in ["VIEWS", "FUNCTIONS", "PROCEDURES"]:
        dev_files = get_sql_files(SRC_DEV / obj_type)
        for dev_file in dev_files:
            pro_file = SRC_PRO / obj_type / dev_file.name
            dev_content = normalize_sql(read_file_content(dev_file))
            pro_content = normalize_sql(read_file_content(pro_file))
            if dev_content != pro_content:
                replace_content = re.sub(r"CREATE ", "CREATE OR REPLACE ", dev_content, count=1, flags=re.IGNORECASE)
                if obj_type == "VIEWS":
                    views_tmp.write(replace_content + "\n")
                else:
                    routines_tmp.write(replace_content + "\n")

    # --- Finalize and Write Migrations ---
    for tmp_file in [tables_tmp, constraints_tmp, indexes_tmp, views_tmp, routines_tmp, types_create_tmp, types_alter_tmp, col_types_tmp]:
        tmp_file.seek(0)
        content = tmp_file.read()
        category = Path(tmp_file.name).stem.replace("_tmp", "")
        write_migration(f"{category}_diff", content)
        tmp_file.close()
        os.remove(tmp_file.name)

    print("Differential migration generation complete.")

if __name__ == "__main__":
    main()