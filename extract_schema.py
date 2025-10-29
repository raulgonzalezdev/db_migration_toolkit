import os
import psycopg2
import pyodbc
from psycopg2 import sql

def extract_schema(conn, db_type, schema='public'):
    """Extracts the schema from a database and returns it as a dictionary."""
    try:
        cursor = conn.cursor()
        schema_data = {}

        if db_type == 'postgresql':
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

        elif db_type == 'sqlserver':
            # Extract all schema names
            cursor.execute("SELECT name FROM sys.schemas WHERE name NOT IN ('guest', 'INFORMATION_SCHEMA', 'sys') AND name NOT LIKE 'db_%'")
            schema_data['schemas'] = [row[0] for row in cursor.fetchall()]

            # Extract tables and their columns
            cursor.execute("""
                SELECT t.name, c.name, ty.name
                FROM sys.tables t
                JOIN sys.columns c ON t.object_id = c.object_id
                JOIN sys.types ty ON c.user_type_id = ty.user_type_id
                JOIN sys.schemas s ON t.schema_id = s.schema_id
                WHERE s.name = ?
                ORDER BY t.name, c.column_id;
            """, (schema,))

            tables = {}
            for table_name, column_name, data_type in cursor.fetchall():
                if table_name not in tables:
                    tables[table_name] = {'name': table_name, 'columns': []}
                tables[table_name]['columns'].append({'name': column_name, 'type': data_type})

            schema_data['tables'] = tables

            # Extract views
            cursor.execute("""
                SELECT name, OBJECT_DEFINITION(object_id)
                FROM sys.views
                WHERE SCHEMA_NAME(schema_id) = ?;
            """, (schema,))

            views = {}
            for view_name, view_definition in cursor.fetchall():
                views[view_name] = {'name': view_name, 'definition': view_definition}

            schema_data['views'] = views

            # Extract functions
            cursor.execute("""
                SELECT o.name, t.name
                FROM sys.objects o
                JOIN sys.types t ON o.type = t.user_type_id
                WHERE o.type_desc = 'SQL_SCALAR_FUNCTION' AND SCHEMA_NAME(o.schema_id) = ?;
            """, (schema,))

            functions = {}
            for function_name, return_type in cursor.fetchall():
                if function_name not in functions:
                    functions[function_name] = {'name': function_name, 'return_type': return_type, 'parameters': []}

            schema_data['functions'] = functions

        return schema_data

    except (psycopg2.Error, pyodbc.Error) as e:
        print(f"Database error: {e}")
        raise Exception(f"Database error: {e}")


if __name__ == "__main__":
    # Example usage:
    # python extract_schema.py <host> <port> <user> <password> <dbname> <output_path>
    import sys
    if len(sys.argv) != 7:
        print("Usage: python extract_schema.py <host> <port> <user> <password> <dbname> <output_path>")
        sys.exit(1)

    host, port, user, password, dbname, output_path = sys.argv[1:]
    extract_schema(host, port, user, password, dbname, output_path)