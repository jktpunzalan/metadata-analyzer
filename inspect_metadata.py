import sqlite3
import json
from pathlib import Path

def main():
    db_path = Path('/app/instance/metadata.db')
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    projects = [dict(row) for row in cur.execute('SELECT id, name FROM projects ORDER BY id')]
    output = []
    for project in projects:
        pid = project['id']
        tables = [dict(row) for row in cur.execute('SELECT id, table_name, row_count FROM tables_metadata WHERE project_id=? ORDER BY table_name', (pid,))]
        project_info = {
            'project': project['name'],
            'table_count': len(tables),
            'sample_tables': []
        }
        for table in tables[:3]:
            columns = [dict(row) for row in cur.execute('SELECT column_name, data_type FROM columns_metadata WHERE table_id=? ORDER BY id', (table['id'],))]
            project_info['sample_tables'].append({
                'table_name': table['table_name'],
                'row_count': table['row_count'],
                'column_count': len(columns),
                'columns': columns[:5]
            })
        output.append(project_info)

    print(json.dumps(output, indent=2))

if __name__ == '__main__':
    main()
