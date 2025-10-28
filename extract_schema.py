import os
import psycopg2
from psycopg2 import sql

def extract_schema(host, port, user, password, dbname, schema='public'):
    """Extracts the schema from a PostgreSQL database and returns it as a dictionary."""
    conn = None
    try:
        conn = psycopg2.connect(
            host=host, port=port, user=user, password=password, dbname=dbname
        )
        cursor = conn.cursor()

        schema_data = {}

        # Extract all schema names
        cursor.execute("""
            SELECT schema_name
            FROM information_schema.schemata
            WHERE schema_name NOT LIKE 'pg_%' AND schema_name != 'information_schema';
        """)
        schema_data['schemas'] = [row[0] for row in cursor.fetchall()]

        # Extract tables and their columns
        cursor.execute("""
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = %s
            ORDER BY table_name, ordinal_position;
        """, (schema,))
        
        tables = {}
        for table_name, column_name, data_type in cursor.fetchall():
            if table_name not in tables:
                tables[table_name] = {'name': table_name, 'columns': []}
            tables[table_name]['columns'].append({'name': column_name, 'type': data_type})
        
        schema_data['tables'] = tables

        # Extract views
        cursor.execute("""
            SELECT table_name, view_definition
            FROM information_schema.views
            WHERE table_schema = %s;
        """, (schema,))
        
        views = {}
        for view_name, view_definition in cursor.fetchall():
            views[view_name] = {'name': view_name, 'definition': view_definition}
        
        schema_data['views'] = views

        # Extract functions
        cursor.execute("""
            SELECT routine_name, data_type
            FROM information_schema.routines
            WHERE specific_schema = %s;
        """, (schema,))
        
        functions = {}
        for function_name, return_type in cursor.fetchall():
            if function_name not in functions:
                functions[function_name] = {'name': function_name, 'return_type': return_type, 'parameters': []}

        # Extract function parameters
        cursor.execute("""
            SELECT specific_name, parameter_name, data_type
            FROM information_schema.parameters
            WHERE specific_schema = %s;
        """, (schema,))

        for specific_name, param_name, param_type in cursor.fetchall():
            # This is a simplified way to match functions; a more robust solution might be needed
            for func_name, func_data in functions.items():
                if specific_name.startswith(func_name):
                    func_data['parameters'].append({'name': param_name, 'type': param_type})
                    break
        
        schema_data['functions'] = functions

        return schema_data

    except psycopg2.Error as e:
        print(f"Database error: {e}")
        return {}
    finally:
        if conn:
            conn.close()

if __name__ == "__main__":
    # Example usage:
    # python extract_schema.py <host> <port> <user> <password> <dbname> <output_path>
    import sys
    if len(sys.argv) != 7:
        print("Usage: python extract_schema.py <host> <port> <user> <password> <dbname> <output_path>")
        sys.exit(1)

    host, port, user, password, dbname, output_path = sys.argv[1:]
    extract_schema(host, port, user, password, dbname, output_path)