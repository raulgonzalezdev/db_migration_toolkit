import os
import re
import hashlib
import shutil
import tempfile
from pathlib import Path

# Configuration
SRC_DIR = Path(os.environ.get("SRC_DIR", "db/pos"))
MIG_DIR = Path(os.environ.get("MIG_DIR", "src/main/resources/db/migration"))
SCHEMA = os.environ.get("SCHEMA", "pos")
MIG_DEDUP_POLICY = os.environ.get("MIG_DEDUP_POLICY", "create_new_version")
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"

def next_version():
    """Calculates the next migration version number."""
    MIG_DIR.mkdir(parents=True, exist_ok=True)
    files = list(MIG_DIR.glob("V*__*.sql"))
    if not files:
        return 1
    max_version = 0
    for f in files:
        match = re.match(r"V(\d+)__.*", f.name)
        if match:
            max_version = max(max_version, int(match.group(1)))
    return max_version + 1

def find_existing_by_category(category):
    """Finds an existing migration file by category."""
    MIG_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(
        MIG_DIR.glob(f"V*__*{category}.sql"),
        key=lambda f: int(re.match(r"V(\d+)__.*", f.name).group(1))
    )
    return files[0] if files else None

def hash_file(file_path):
    """Computes the hash of a file."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(4096), b""):
            h.update(chunk)
    return h.hexdigest()

def normalize_to_tmp(src_path):
    """Normalizes a file and returns the path to the temporary normalized file."""
    with open(src_path, "r", encoding="utf-8", errors="ignore") as src_file:
        content = src_file.read()
    
    # Remove carriage returns and trailing whitespace
    normalized_content = content.replace("\\r", "")
    normalized_content = "\\n".join(line.rstrip() for line in normalized_content.splitlines())

    # Create a temporary file to store the normalized content
    tmp_file = tempfile.NamedTemporaryFile(mode="w+", delete=False, encoding="utf-8")
    tmp_file.write(normalized_content)
    tmp_file.close()
    
    return tmp_file.name

def build_header():
    """Builds the standard header for migration files."""
    return f"""-- Schema: {SCHEMA}
-- Note: Flyway runs each migration in a transaction
SET LOCAL search_path TO {SCHEMA};

"""

def order_constraints(in_file, out_file):
    """Orders constraints by type: PK, UNIQUE, CHECK, FK."""
    if not in_file.exists():
        out_file.touch()
        return

    constraints = []
    with open(in_file, "r") as f:
        for line in f:
            key = 50
            if "PRIMARY KEY" in line:
                key = 10
            elif "UNIQUE" in line:
                key = 20
            elif "CHECK" in line:
                key = 30
            elif "FOREIGN KEY" in line:
                key = 40
            constraints.append((key, line))
    
    constraints.sort()
    
    with open(out_file, "w") as f:
        for _, line in constraints:
            f.write(line)

def write_migration(category, content_tmp_path):
    """Writes a migration file, handling deduplication."""
    content_tmp = Path(content_tmp_path)
    if not content_tmp.exists() or content_tmp.stat().st_size == 0:
        print(f"[SKIP] {category}: empty content; not creating/updating file")
        return

    final_tmp_path = Path(tempfile.mktemp())
    with open(final_tmp_path, "w") as final_tmp:
        final_tmp.write(build_header())
        with open(content_tmp, "r") as content_f:
            content = content_f.read()
            # Filter out transaction control statements
            content = re.sub(r"^[\\s]*BEGIN;[\\s]*$\\n", "", content, flags=re.MULTILINE)
            content = re.sub(r"^[\\s]*COMMIT;[\\s]*$\\n", "", content, flags=re.MULTILINE)
            content = re.sub(r"^[\\s]*ROLLBACK;[\\s]*$\\n", "", content, flags=re.MULTILINE)
            content = re.sub(r"^[\\s]*START TRANSACTION;[\\s]*$\\n", "", content, flags=re.MULTILINE)
            final_tmp.write(content)

    existing = find_existing_by_category(category)

    if DRY_RUN:
        if existing:
            new_norm_path = normalize_to_tmp(final_tmp_path)
            old_norm_path = normalize_to_tmp(existing)
            new_h = hash_file(new_norm_path)
            old_h = hash_file(old_norm_path)
            os.remove(new_norm_path)
            os.remove(old_norm_path)

            if new_h == old_h:
                print(f"[DRY-RUN] {category}: no changes; would reuse {existing}")
            elif MIG_DEDUP_POLICY == "update_existing":
                print(f"[DRY-RUN] {category}: would update {existing}")
            elif MIG_DEDUP_POLICY == "skip_if_exists":
                print(f"[DRY-RUN] {category}: would skip (exists {existing}); policy=skip_if_exists")
            else: # create_new_version
                v = next_version()
                target = MIG_DIR / f"V{v}__{category}.sql"
                print(f"[DRY-RUN] {category}: would create {target} (new version)")
        else:
            v = next_version()
            target = MIG_DIR / f"V{v}__{category}.sql"
            print(f"[DRY-RUN] {category}: would create {target}")
        os.remove(final_tmp_path)
        return

    if existing:
        new_norm_path = normalize_to_tmp(final_tmp_path)
        old_norm_path = normalize_to_tmp(existing)
        new_h = hash_file(new_norm_path)
        old_h = hash_file(old_norm_path)
        os.remove(new_norm_path)
        os.remove(old_norm_path)

        if new_h == old_h:
            print(f"[SKIP] {category}: no changes; reusing {existing}")
        elif MIG_DEDUP_POLICY == "update_existing":
            shutil.copy(final_tmp_path, existing)
            print(f"[UPDATE] {category}: updated content in {existing}")
        elif MIG_DEDUP_POLICY == "skip_if_exists":
            print(f"[SKIP] {category}: already exists ({existing}); policy=skip_if_exists")
        else: # create_new_version
            v = next_version()
            target = MIG_DIR / f"V{v}__{category}.sql"
            shutil.copy(final_tmp_path, target)
            print(f"[NEW] {category}: created {target}")
    else:
        v = next_version()
        target = MIG_DIR / f"V{v}__{category}.sql"
        shutil.copy(final_tmp_path, target)
        print(f"[CREATE] {category}: created {target}")
    
    os.remove(final_tmp_path)

def main():
    """Main function to convert DDL to Flyway migrations."""
    MIG_DIR.mkdir(parents=True, exist_ok=True)

    # Temporary files for different categories
    tmp_files = {
        "schema": tempfile.NamedTemporaryFile(mode="w", delete=False),
        "tables": tempfile.NamedTemporaryFile(mode="w", delete=False),
        "constraints": tempfile.NamedTemporaryFile(mode="w", delete=False),
        "indexes": tempfile.NamedTemporaryFile(mode="w", delete=False),
        "views": tempfile.NamedTemporaryFile(mode="w", delete=False),
        "routines": tempfile.NamedTemporaryFile(mode="w", delete=False),
    }

    # Create schema
    tmp_files["schema"].write(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA};\\n")

    # Process tables, constraints, and indexes
    table_files = list((SRC_DIR / "TABLES").rglob("*.sql"))
    for f in table_files:
        with open(f, "r") as sql_file:
            content = sql_file.read()
            # Extract CREATE TABLE
            create_table_match = re.search(r"CREATE\\s+TABLE\\s+.*?;", content, re.DOTALL)
            if create_table_match:
                create_table_statement = create_table_match.group(0)
                # Make it idempotent
                create_table_statement = re.sub(r"CREATE\\s+TABLE", "CREATE TABLE IF NOT EXISTS", create_table_statement, count=1)
                tmp_files["tables"].write(create_table_statement + "\\n\\n")

            # Extract constraints
            for constraint in re.findall(r"ALTER TABLE .*?;", content, re.DOTALL):
                tmp_files["constraints"].write(constraint + "\\n")

            # Extract indexes (excluding primary keys)
            for index in re.findall(r"CREATE (?:UNIQUE )?INDEX .*?;", content, re.DOTALL):
                if "_pkey" not in index:
                    # Make it idempotent
                    index = re.sub(r"CREATE (UNIQUE )?INDEX", r"CREATE \\1INDEX IF NOT EXISTS", index)
                    tmp_files["indexes"].write(index + "\\n")

    # Order constraints
    tmp_files["constraints"].close()
    ordered_constraints_tmp = tempfile.NamedTemporaryFile(mode="w", delete=False)
    order_constraints(Path(tmp_files["constraints"].name), Path(ordered_constraints_tmp.name))
    os.remove(tmp_files["constraints"].name)
    tmp_files["constraints"] = ordered_constraints_tmp

    # Process views
    views_dir = SRC_DIR / "VIEWS"
    if views_dir.exists():
        for f in views_dir.rglob("*.sql"):
            with open(f, "r") as view_file:
                content = view_file.read()
                if "CREATE OR REPLACE VIEW" in content:
                    tmp_files["views"].write(content + "\\n\\n")
                else:
                    tmp_files["views"].write(content + "\\n\\n")

    # Process functions and procedures
    for routine_type in ["FUNCTIONS", "PROCEDURES"]:
        routine_dir = SRC_DIR / routine_type
        if routine_dir.exists():
            for f in routine_dir.rglob("*.sql"):
                with open(f, "r") as routine_file:
                    tmp_files["routines"].write(routine_file.read() + "\\n\\n")

    # Close all temporary files
    for tmp in tmp_files.values():
        tmp.close()

    # Write migrations
    print("[SKIP] create_pos_schema: omitted (schema existing)")
    write_migration(f"create_{SCHEMA}_tables", tmp_files["tables"].name)
    write_migration(f"add_{SCHEMA}_constraints", tmp_files["constraints"].name)
    write_migration(f"create_{SCHEMA}_indexes", tmp_files["indexes"].name)
    write_migration(f"create_{SCHEMA}_views", tmp_files["views"].name)
    write_migration(f"create_{SCHEMA}_routines", tmp_files["routines"].name)

    # Clean up temporary files
    for tmp in tmp_files.values():
        os.remove(tmp.name)

    print("Deduplication completed.")

if __name__ == "__main__":
    main()