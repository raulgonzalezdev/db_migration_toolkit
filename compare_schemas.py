def compare_schemas(source_schema, target_schema):
    """
    Compares two database schemas and returns a dictionary with the differences.
    """
    new_tables = set(source_schema.keys()) - set(target_schema.keys())
    missing_tables = set(target_schema.keys()) - set(source_schema.keys())
    
    changed_tables = {}
    common_tables = set(source_schema.keys()) & set(target_schema.keys())
    
    for table in common_tables:
        source_table = source_schema[table]
        target_table = target_schema[table]
        
        source_cols = {col['name']: col for col in source_table['columns']}
        target_cols = {col['name']: col for col in target_table['columns']}
        
        new_columns = set(source_cols.keys()) - set(target_cols.keys())
        missing_columns = set(target_cols.keys()) - set(source_cols.keys())
        
        changed_columns = []
        for col_name in set(source_cols.keys()) & set(target_cols.keys()):
            if source_cols[col_name]['type'] != target_cols[col_name]['type']:
                changed_columns.append({
                    'column_name': col_name,
                    'source_type': source_cols[col_name]['type'],
                    'target_type': target_cols[col_name]['type']
                })
        
        if new_columns or missing_columns or changed_columns:
            changed_tables[table] = {
                'new_columns': [{'name': col, 'type': source_cols[col]['type']} for col in new_columns],
                'missing_columns': [{'name': col, 'type': target_cols[col]['type']} for col in missing_columns],
                'changed_columns': changed_columns
            }
            
    return {
        'new_tables': list(new_tables),
        'missing_tables': list(missing_tables),
        'changed_tables': changed_tables
    }