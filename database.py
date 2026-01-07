# database.py
import sqlite3
import os
from pathlib import Path
import time
import ast
import json


def safe_eval(value_str):
    """Safely evaluate stored values, handling various formats"""
    if not value_str:
        return []

    # Handle bytes objects from SQLite
    if isinstance(value_str, bytes):
        value_str = value_str.decode('utf-8')
    
    try:
        # First try ast.literal_eval for safe evaluation
        return ast.literal_eval(value_str)
    except (ValueError, SyntaxError):
        try:
            # Try JSON parsing
            return json.loads(value_str)
        except json.JSONDecodeError:
            try:
                # If it's a string representation, try to parse it manually
                if value_str.startswith('[') and value_str.endswith(']'):
                    # Simple list parsing for basic cases
                    content = value_str[1:-1].strip()
                    if not content:
                        return []
                    # Split by comma and clean up each value
                    items = []
                    for item in content.split(','):
                        item = item.strip()
                        if item.startswith("'") and item.endswith("'"):
                            items.append(item[1:-1])
                        elif item.startswith('"') and item.endswith('"'):
                            items.append(item[1:-1])
                        else:
                            # Try to convert to appropriate type
                            try:
                                if '.' in item:
                                    items.append(float(item))
                                else:
                                    items.append(int(item))
                            except ValueError:
                                items.append(str(item))
                    return items
                elif value_str.startswith('{') and value_str.endswith('}'):
                    # Simple dict parsing - return empty dict for now to avoid errors
                    return {}
                else:
                    # Just return as string
                    return [value_str]
            except Exception:
                # Last resort - return empty list/dict
                return [] if value_str.startswith('[') else {}


def normalize_metadata_value(value):
    """Recursively convert metadata values to JSON-serializable primitives"""
    if isinstance(value, bytes):
        if len(value) == 0:
            return ''
        # Handle packed boolean/integer bytes (e.g., b'\x00', b'\x01')
        if len(value) == 1:
            byte_val = value[0]
            if byte_val in (0, 1):
                return byte_val
            return chr(byte_val)
        try:
            decoded = value.decode('utf-8').strip()
        except UnicodeDecodeError:
            decoded = value.decode('latin1', errors='replace').strip()
        if decoded == '':
            return ''
        # Attempt numeric conversion before falling back to string
        try:
            return int(decoded)
        except ValueError:
            try:
                return float(decoded)
            except ValueError:
                return decoded
    if isinstance(value, list):
        return [normalize_metadata_value(item) for item in value]
    if isinstance(value, tuple):
        return [normalize_metadata_value(item) for item in value]
    if isinstance(value, set):
        return [normalize_metadata_value(item) for item in value]
    if isinstance(value, dict):
        return {normalize_metadata_value(key): normalize_metadata_value(val)
                for key, val in value.items()}
    return value


def normalize_row(row):
    """Convert sqlite3.Row or dict values to JSON-safe types"""
    if row is None:
        return None
    if isinstance(row, dict):
        return {key: normalize_metadata_value(value) for key, value in row.items()}
    if isinstance(row, sqlite3.Row):
        return {key: normalize_metadata_value(row[key]) for key in row.keys()}
    raise TypeError(f"Unsupported row type: {type(row)}")


def normalize_int(value, default=0):
    value = normalize_metadata_value(value)
    if value is None or value == '':
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_bool(value, default=False):
    value = normalize_metadata_value(value)
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {'1', 'true', 't', 'yes', 'y'}:
            return True
        if lowered in {'0', 'false', 'f', 'no', 'n'}:
            return False
    return bool(value)


DB_PATH = 'instance/metadata.db'


def get_connection():
    """Get a database connection with proper settings"""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(force=False):
    """Initialize the database with all required tables"""
    if force and os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Removed existing database: {DB_PATH}")

    conn = get_connection()
    try:
        c = conn.cursor()

        # Create projects table
        c.execute('''
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                source_type TEXT NOT NULL,
                config TEXT NOT NULL,
                description TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_scanned TIMESTAMP
            )
        ''')

        # Create tables_metadata
        c.execute('''
            CREATE TABLE IF NOT EXISTS tables_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                table_name TEXT NOT NULL,
                description TEXT,
                row_count INTEGER,
                source_type TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                has_phi BOOLEAN DEFAULT FALSE,
                primary_key TEXT,
                FOREIGN KEY (project_id) REFERENCES projects(id)
            )
        ''')

        # Create columns_metadata
        c.execute('''
            CREATE TABLE IF NOT EXISTS columns_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER,
                column_name TEXT NOT NULL,
                data_type TEXT,
                description TEXT,
                nullable BOOLEAN,
                unique_count INTEGER,
                sample_values TEXT,
                min_value TEXT,
                max_value TEXT,
                common_values TEXT,
                has_phi BOOLEAN DEFAULT FALSE,
                FOREIGN KEY (table_id) REFERENCES tables_metadata(id)
            )
        ''')

        # Create value_metadata
        c.execute('''
            CREATE TABLE IF NOT EXISTS value_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER,
                column_name TEXT NOT NULL,
                value TEXT NOT NULL,
                description TEXT,
                frequency INTEGER,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (table_id) REFERENCES tables_metadata(id),
                UNIQUE(table_id, column_name, value)
            )
        ''')

        # Create email_configuration table
        c.execute('''
            CREATE TABLE IF NOT EXISTS email_configuration (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                smtp_server TEXT NOT NULL,
                smtp_port INTEGER NOT NULL DEFAULT 587,
                smtp_username TEXT NOT NULL,
                smtp_password TEXT NOT NULL,
                use_tls BOOLEAN DEFAULT TRUE,
                from_email TEXT NOT NULL,
                from_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Create authorized_emails table
        c.execute('''
            CREATE TABLE IF NOT EXISTS authorized_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_email_sent TIMESTAMP,
                is_active BOOLEAN DEFAULT TRUE
            )
        ''')

        # Create email_log table
        c.execute('''
            CREATE TABLE IF NOT EXISTS email_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient_email TEXT NOT NULL,
                recipient_name TEXT,
                subject TEXT NOT NULL,
                body TEXT,
                status TEXT NOT NULL,
                error_message TEXT,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                email_type TEXT DEFAULT 'manual'
            )
        ''')

        conn.commit()
        print("Database initialized successfully")

        # Verify tables were created
        c.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = c.fetchall()
        print(f"Created tables: {[t[0] for t in tables]}")

        return True
    except Exception as e:
        print(f"Error initializing database: {str(e)}")
        conn.rollback()
        return False
    finally:
        conn.close()


def verify_tables():
    """Verify that all required tables exist"""
    conn = get_connection()
    try:
        c = conn.cursor()

        # Check each required table
        required_tables = ['projects', 'tables_metadata', 'columns_metadata', 'value_metadata', 
                          'email_configuration', 'authorized_emails', 'email_log']
        missing_tables = []

        for table in required_tables:
            c.execute(f"SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
            if not c.fetchone():
                missing_tables.append(table)

        if missing_tables:
            print(f"Missing tables: {missing_tables}")
            return False

        return True
    except Exception as e:
        print(f"Error verifying tables: {str(e)}")
        return False
    finally:
        conn.close()


def ensure_database():
    """Ensure database exists and has correct structure"""
    max_attempts = 3
    for attempt in range(max_attempts):
        if verify_tables():
            # Run migrations after verification
            if migrate_database():
                return True
        print(f"Database verification failed, attempt {attempt + 1} of {max_attempts}")
        init_db(force=(attempt > 0))
        time.sleep(1)  # Wait a bit between attempts

    migrate_database()
    return verify_tables()


def migrate_database():
    """Apply database migrations for schema updates"""
    try:
        conn = get_connection()
        c = conn.cursor()
        
        # Check if has_phi column exists in columns_metadata
        c.execute("PRAGMA table_info(columns_metadata)")
        columns = [column[1] for column in c.fetchall()]
        
        if 'has_phi' not in columns:
            print("Adding has_phi column to columns_metadata table...")
            c.execute('ALTER TABLE columns_metadata ADD COLUMN has_phi BOOLEAN DEFAULT FALSE')
            conn.commit()
            print("Migration completed: has_phi column added")
        
        conn.close()
        return True
    except Exception as e:
        print(f"Migration error: {str(e)}")
        return False


def get_all_metadata(project_id=None):
    """Retrieve all metadata from the database for a specific project"""
    if not ensure_database():
        return {}, True

    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # Check if tables exist and have data
        if project_id:
            c.execute("SELECT COUNT(*) FROM tables_metadata WHERE project_id = ?", (project_id,))
        else:
            c.execute("SELECT COUNT(*) FROM tables_metadata")
        table_count = c.fetchone()[0]

        if table_count == 0:
            return {}, True

        # Get all tables with their columns
        if project_id:
            c.execute('''
                SELECT 
                    tm.id, tm.table_name, tm.description, tm.row_count,
                    tm.has_phi, tm.primary_key,
                    cm.column_name, cm.data_type, cm.description as column_description,
                    cm.nullable, cm.unique_count, cm.sample_values,
                    cm.min_value, cm.max_value, cm.common_values, cm.has_phi as column_has_phi
                FROM tables_metadata tm
                LEFT JOIN columns_metadata cm ON tm.id = cm.table_id
                WHERE tm.project_id = ?
                ORDER BY tm.table_name, cm.column_name
            ''', (project_id,))
        else:
            c.execute('''
                SELECT 
                    tm.id, tm.table_name, tm.description, tm.row_count,
                    tm.has_phi, tm.primary_key,
                    cm.column_name, cm.data_type, cm.description as column_description,
                    cm.nullable, cm.unique_count, cm.sample_values,
                    cm.min_value, cm.max_value, cm.common_values, cm.has_phi as column_has_phi
                FROM tables_metadata tm
                LEFT JOIN columns_metadata cm ON tm.id = cm.table_id
                ORDER BY tm.table_name, cm.column_name
            ''')

        results = c.fetchall()
        metadata = {}

        for row in results:
            table_name = normalize_metadata_value(row['table_name'])
            if table_name not in metadata:
                metadata[table_name] = {
                    'id': row['id'],
                    'description': normalize_metadata_value(row['description']) or '',
                    'row_count': normalize_metadata_value(row['row_count']),
                    'has_phi': row['has_phi'],
                    'primary_key': normalize_metadata_value(row['primary_key']),
                    'columns': []
                }
            if row['column_name']:  # Some tables might not have columns yet
                metadata[table_name]['columns'].append({
                    'name': normalize_metadata_value(row['column_name']),
                    'type': normalize_metadata_value(row['data_type']),
                    'description': normalize_metadata_value(row['column_description']) or '',
                    'nullable': row['nullable'],
                    'unique_count': row['unique_count'],
                    'sample_values': normalize_metadata_value(safe_eval(row['sample_values'])) if row['sample_values'] else [],
                    'min_value': normalize_metadata_value(row['min_value']),
                    'max_value': normalize_metadata_value(row['max_value']),
                    'common_values': normalize_metadata_value(safe_eval(row['common_values'])) if row['common_values'] else {},
                    'has_phi': row['column_has_phi'] if row['column_has_phi'] is not None else False
                })

        return metadata, False

    except Exception as e:
        print(f"Error in get_all_metadata: {str(e)}")
        return {}, True
    finally:
        conn.close()


def update_description(data):
    """Update description for project, table, or column"""
    if not ensure_database():
        raise Exception("Database not properly initialized")

    conn = get_connection()
    try:
        c = conn.cursor()

        if data['type'] == 'project':
            print(f"Updating project description for ID: {data['id']}")
            c.execute('''
                UPDATE projects
                SET description = ?
                WHERE id = ?
            ''', (data['description'], data['id']))
        elif data['type'] == 'table':
            print(f"Updating table description for ID: {data['id']}")
            c.execute('''
                UPDATE tables_metadata
                SET description = ?
                WHERE id = ?
            ''', (data['description'], data['id']))
        else:  # column
            print(f"Updating column description for table_id: {data['table_id']}, column: {data['column_name']}")
            c.execute('''
                UPDATE columns_metadata
                SET description = ?
                WHERE table_id = ? AND column_name = ?
            ''', (data['description'], data['table_id'], data['column_name']))

        # Print number of rows affected
        print(f"Rows affected: {c.rowcount}")
        conn.commit()

    except Exception as e:
        print(f"Error updating description: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def get_column_details(table_id, column_name):
    """Get detailed information about a specific column"""
    if not ensure_database():
        raise Exception("Database not properly initialized")

    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # Get basic column information
        c.execute('''
            SELECT 
                tm.table_name,
                cm.*,
                tm.row_count as total_rows
            FROM columns_metadata cm
            JOIN tables_metadata tm ON cm.table_id = tm.id
            WHERE cm.table_id = ? AND cm.column_name = ?
        ''', (table_id, column_name))

        column_info = dict(c.fetchone())

        # Get value descriptions and frequencies
        c.execute('''
            SELECT value, description, frequency
            FROM value_metadata
            WHERE table_id = ? AND column_name = ?
            ORDER BY frequency DESC
        ''', (table_id, column_name))

        value_info = [dict(row) for row in c.fetchall()]

        return column_info, value_info

    except Exception as e:
        print(f"Error getting column details: {str(e)}")
        raise
    finally:
        conn.close()


def update_value_frequencies(table_id, column_name, value_counts):
    """Update frequency counts for values in a column"""
    if not ensure_database():
        raise Exception("Database not properly initialized")

    conn = get_connection()
    try:
        c = conn.cursor()

        for value, count in value_counts.items():
            c.execute('''
                INSERT INTO value_metadata (table_id, column_name, value, frequency)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(table_id, column_name, value) 
                DO UPDATE SET frequency = excluded.frequency
            ''', (table_id, column_name, str(value), count))

        conn.commit()

    except Exception as e:
        print(f"Error updating value frequencies: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()

def save_metadata(metadata, project_id):
    """Save extracted metadata to SQLite database for a specific project"""
    if not ensure_database():
        raise Exception("Failed to initialize database properly")

    conn = get_connection()
    try:
        c = conn.cursor()

        # Clear existing data for this project
        print(f"Clearing existing data for project {project_id}...")
        c.execute('DELETE FROM value_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM columns_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM tables_metadata WHERE project_id = ?', (project_id,))

        # Save new data
        for table in metadata:
            print(f"Saving table: {table['table_name']}")
            c.execute('''
                INSERT INTO tables_metadata 
                (project_id, table_name, source_type, row_count, has_phi, primary_key)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (project_id, table['table_name'], table['source_type'], table['row_count'],
                  table['has_phi'], table['primary_key']))

            table_id = c.lastrowid

            for column in table['columns']:
                print(f"Saving column: {column['column_name']}")
                c.execute('''
                    INSERT INTO columns_metadata 
                    (table_id, column_name, data_type, description, nullable, unique_count,
                     sample_values, min_value, max_value, common_values, has_phi)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (table_id, column['column_name'], column['data_type'],
                      column.get('description', ''), column['nullable'], column['unique_count'],
                      column['sample_values'], column['min_value'],
                      column['max_value'], column['common_values'], column.get('has_phi', False)))

        # Update project last_scanned timestamp
        c.execute('UPDATE projects SET last_scanned = CURRENT_TIMESTAMP WHERE id = ?', (project_id,))

        conn.commit()
        print("Metadata save completed successfully")
    except Exception as e:
        print(f"Error in save_metadata: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def get_project_by_id(project_id):
    """Get project information by ID"""
    if not ensure_database():
        return None

    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('SELECT * FROM projects WHERE id = ?', (project_id,))
        result = c.fetchone()
        return dict(result) if result else None
    except Exception as e:
        print(f"Error getting project: {str(e)}")
        return None
    finally:
        conn.close()


def get_project_by_name(name):
    """Get project information by name"""
    if not ensure_database():
        return None

    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('SELECT * FROM projects WHERE name = ?', (name,))
        result = c.fetchone()
        return dict(result) if result else None
    except Exception as e:
        print(f"Error getting project: {str(e)}")
        return None
    finally:
        conn.close()


def create_project(name, source_type, config, description=None):
    """Create a new project"""
    if not ensure_database():
        raise Exception("Database not properly initialized")

    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            INSERT INTO projects (name, source_type, config, description)
            VALUES (?, ?, ?, ?)
        ''', (name, source_type, config, description))
        project_id = c.lastrowid
        conn.commit()
        return project_id
    except Exception as e:
        print(f"Error creating project: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def list_projects():
    """List all projects"""
    if not ensure_database():
        return []

    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('SELECT * FROM projects ORDER BY name')
        return [normalize_row(row) for row in c.fetchall()]
    except Exception as e:
        print(f"Error listing projects: {str(e)}")
        return []
    finally:
        conn.close()


def delete_project(project_id):
    """Delete a project and all its metadata"""
    if not ensure_database():
        raise Exception("Database not properly initialized")

    conn = get_connection()
    try:
        c = conn.cursor()
        # Delete in correct order due to foreign key constraints
        c.execute('DELETE FROM value_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM columns_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM tables_metadata WHERE project_id = ?', (project_id,))
        c.execute('DELETE FROM projects WHERE id = ?', (project_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error deleting project: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


# Email Management Functions

def get_email_configuration():
    """Get the current email configuration"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('SELECT * FROM email_configuration ORDER BY created_at DESC LIMIT 1')
        row = c.fetchone()
        if row:
            columns = [desc[0] for desc in c.description]
            return dict(zip(columns, row))
        return None
    except Exception as e:
        print(f"Error getting email configuration: {str(e)}")
        return None
    finally:
        conn.close()


def save_email_configuration(config):
    """Save or update email configuration"""
    conn = get_connection()
    try:
        c = conn.cursor()
        # Delete existing configuration (only keep one)
        c.execute('DELETE FROM email_configuration')
        
        # Insert new configuration
        c.execute('''
            INSERT INTO email_configuration 
            (smtp_server, smtp_port, smtp_username, smtp_password, use_tls, from_email, from_name)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            config['smtp_server'],
            config['smtp_port'],
            config['smtp_username'],
            config['smtp_password'],
            config['use_tls'],
            config['from_email'],
            config.get('from_name')
        ))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error saving email configuration: {str(e)}")
        conn.rollback()
        return False
    finally:
        conn.close()


def get_authorized_emails():
    """Get all authorized email addresses"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('SELECT * FROM authorized_emails ORDER BY name')
        rows = c.fetchall()
        columns = [desc[0] for desc in c.description]
        return [dict(zip(columns, row)) for row in rows]
    except Exception as e:
        print(f"Error getting authorized emails: {str(e)}")
        return []
    finally:
        conn.close()


def add_authorized_email(name, email):
    """Add a new authorized email address"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('INSERT INTO authorized_emails (name, email) VALUES (?, ?)', (name, email))
        conn.commit()
        return c.lastrowid
    except sqlite3.IntegrityError:
        raise ValueError("Email address already exists")
    except Exception as e:
        print(f"Error adding authorized email: {str(e)}")
        conn.rollback()
        return None
    finally:
        conn.close()


def update_authorized_email(email_id, name, email):
    """Update an authorized email address"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('UPDATE authorized_emails SET name = ?, email = ? WHERE id = ?', (name, email, email_id))
        conn.commit()
        return c.rowcount > 0
    except sqlite3.IntegrityError:
        raise ValueError("Email address already exists")
    except Exception as e:
        print(f"Error updating authorized email: {str(e)}")
        conn.rollback()
        return False
    finally:
        conn.close()


def delete_authorized_email(email_id):
    """Delete an authorized email address"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('DELETE FROM authorized_emails WHERE id = ?', (email_id,))
        conn.commit()
        return c.rowcount > 0
    except Exception as e:
        print(f"Error deleting authorized email: {str(e)}")
        conn.rollback()
        return False
    finally:
        conn.close()


def log_email(recipient_email, recipient_name, subject, body, status, error_message=None, email_type='manual'):
    """Log an email send attempt"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            INSERT INTO email_log 
            (recipient_email, recipient_name, subject, body, status, error_message, email_type)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (recipient_email, recipient_name, subject, body, status, error_message, email_type))
        conn.commit()
        
        # Update last_email_sent for authorized email
        c.execute('UPDATE authorized_emails SET last_email_sent = CURRENT_TIMESTAMP WHERE email = ?', (recipient_email,))
        conn.commit()
        
        return c.lastrowid
    except Exception as e:
        print(f"Error logging email: {str(e)}")
        conn.rollback()
        return None
    finally:
        conn.close()


def get_email_log(limit=100):
    """Get email log entries"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('SELECT * FROM email_log ORDER BY sent_at DESC LIMIT ?', (limit,))
        rows = c.fetchall()
        columns = [desc[0] for desc in c.description]
        return [dict(zip(columns, row)) for row in rows]
    except Exception as e:
        print(f"Error getting email log: {str(e)}")
        return []
    finally:
        conn.close()


def is_email_authorized(email):
    """Check if an email address is authorized"""
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('SELECT id FROM authorized_emails WHERE email = ? AND is_active = 1', (email,))
        return c.fetchone() is not None
    except Exception as e:
        print(f"Error checking authorized email: {str(e)}")
        return False
    finally:
        conn.close()


def clear_project_metadata(project_id):
    """Clear all metadata for a specific project"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        # Delete in correct order due to foreign key constraints
        c.execute('DELETE FROM value_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM columns_metadata WHERE table_id IN (SELECT id FROM tables_metadata WHERE project_id = ?)', (project_id,))
        c.execute('DELETE FROM tables_metadata WHERE project_id = ?', (project_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error clearing project metadata: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def save_table_metadata(project_id, table_name, row_count, source_type='CSV', has_phi=False, description=''):
    """Save table metadata to database"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            INSERT INTO tables_metadata 
            (project_id, table_name, source_type, row_count, has_phi, description)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (project_id, table_name, source_type, row_count, has_phi, description))
        table_id = c.lastrowid
        conn.commit()
        return table_id
    except Exception as e:
        print(f"Error saving table metadata: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def save_column_metadata(table_id, column_name, data_type, description='', nullable=True, 
                        unique_count=0, sample_values='', min_value=None, max_value=None, 
                        common_values='', is_primary_key=False, is_phi=False):
    """Save column metadata to database"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            INSERT INTO columns_metadata 
            (table_id, column_name, data_type, description, nullable, unique_count,
             sample_values, min_value, max_value, common_values, has_phi)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (table_id, column_name, data_type, description, nullable, unique_count,
              sample_values, min_value, max_value, common_values, is_phi))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error saving column metadata: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def save_value_metadata(table_id, column_name, value, frequency, description=''):
    """Save value metadata to database"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            INSERT OR REPLACE INTO value_metadata 
            (table_id, column_name, value, frequency, description)
            VALUES (?, ?, ?, ?, ?)
        ''', (table_id, column_name, value, frequency, description))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error saving value metadata: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def update_project_last_scanned(project_id):
    """Update the last_scanned timestamp for a project"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('UPDATE projects SET last_scanned = CURRENT_TIMESTAMP WHERE id = ?', (project_id,))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating project last_scanned: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def update_project_config(project_id, config):
    """Update the configuration for a project"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('UPDATE projects SET config = ? WHERE id = ?', (config, project_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating project config: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def get_table_by_id(table_id):
    """Get table information by ID"""
    if not ensure_database():
        return None
    
    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('SELECT * FROM tables_metadata WHERE id = ?', (table_id,))
        result = c.fetchone()
        return dict(result) if result else None
    except Exception as e:
        print(f"Error getting table: {str(e)}")
        return None
    finally:
        conn.close()


def update_table_description(table_id, description):
    """Update table description"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('UPDATE tables_metadata SET description = ? WHERE id = ?', (description, table_id))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating table description: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def update_column_description(table_id, column_name, description):
    """Update column description"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        c.execute('''
            UPDATE columns_metadata 
            SET description = ? 
            WHERE table_id = ? AND column_name = ?
        ''', (description, table_id, column_name))
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating column description: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()


def get_column_metadata(table_id, column_name):
    """Get column metadata"""
    if not ensure_database():
        return None
    
    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('''
            SELECT cm.*, tm.table_name, tm.row_count as total_rows
            FROM columns_metadata cm
            JOIN tables_metadata tm ON cm.table_id = tm.id
            WHERE cm.table_id = ? AND cm.column_name = ?
        ''', (table_id, column_name))
        result = c.fetchone()
        return dict(result) if result else None
    except Exception as e:
        print(f"Error getting column metadata: {str(e)}")
        return None
    finally:
        conn.close()


def get_value_metadata(table_id, column_name):
    """Get value metadata for a column"""
    if not ensure_database():
        return []
    
    conn = get_connection()
    try:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute('''
            SELECT value, description, frequency
            FROM value_metadata
            WHERE table_id = ? AND column_name = ?
            ORDER BY frequency DESC
        ''', (table_id, column_name))
        return [dict(row) for row in c.fetchall()]
    except Exception as e:
        print(f"Error getting value metadata: {str(e)}")
        return []
    finally:
        conn.close()


def update_value_description(table_id, column_name, value, description):
    """Update description for a specific value"""
    if not ensure_database():
        raise Exception("Database not properly initialized")
    
    conn = get_connection()
    try:
        c = conn.cursor()
        # Check if value metadata exists
        c.execute('''
            SELECT id FROM value_metadata 
            WHERE table_id = ? AND column_name = ? AND value = ?
        ''', (table_id, column_name, value))
        
        if c.fetchone():
            # Update existing
            c.execute('''
                UPDATE value_metadata 
                SET description = ? 
                WHERE table_id = ? AND column_name = ? AND value = ?
            ''', (description, table_id, column_name, value))
        else:
            # Insert new
            c.execute('''
                INSERT INTO value_metadata 
                (table_id, column_name, value, description, frequency)
                VALUES (?, ?, ?, ?, 0)
            ''', (table_id, column_name, value, description))
        
        conn.commit()
        return True
    except Exception as e:
        print(f"Error updating value description: {str(e)}")
        conn.rollback()
        raise
    finally:
        conn.close()