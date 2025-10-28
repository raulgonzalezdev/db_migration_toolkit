from sqlalchemy import create_engine, inspect

def get_engine(db_type, user, password, host, port, db_name):
    """Creates a SQLAlchemy engine for the specified database type."""
    if db_type == "postgresql":
        url = f"postgresql://{user}:{password}@{host}:{port}/{db_name}"
    elif db_type == "sqlserver":
        url = f"mssql+pyodbc://{user}:{password}@{host}:{port}/{db_name}?driver=ODBC+Driver+17+for+SQL+Server"
    else:
        raise ValueError(f"Unsupported database type: {db_type}")
    return create_engine(url)

def get_tables(engine):
    """Returns a list of table names from the database."""
    inspector = inspect(engine)
    return inspector.get_table_names()