# sqlite_scanner.py
import sqlite3
import pandas as pd
from pathlib import Path
from typing import List, Dict, Any

def get_sqlite_column_stats(conn: sqlite3.Connection, table_name: str, column_name: str, sample_size: int = 1000) -> Dict[str, Any]:
    """Calculate detailed statistics for a SQLite column"""
    try:
        # Get column info from pragma
        cursor = conn.cursor()
        cursor.execute(f"PRAGMA table_info({table_name})")
        columns_info = cursor.fetchall()
        
        column_info = None
        for col_info in columns_info:
            if col_info[1] == column_name:  # col_info[1] is column name
                column_info = col_info
                break
        
        if not column_info:
            return {
                'nullable': True,
                'unique_count': 0,
                'sample_values': [],
                'common_values': {},
                'min_value': None,
                'max_value': None
            }
        
        # Get basic stats
        cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
        total_rows = cursor.fetchone()[0]
        
        cursor.execute(f"SELECT COUNT(DISTINCT {column_name}) FROM {table_name}")
        unique_count = cursor.fetchone()[0]
        
        cursor.execute(f"SELECT COUNT(*) FROM {table_name} WHERE {column_name} IS NULL")
        null_count = cursor.fetchone()[0]
        
        # Get sample values
        cursor.execute(f"SELECT {column_name} FROM {table_name} WHERE {column_name} IS NOT NULL LIMIT 5")
        sample_values = [row[0] for row in cursor.fetchall()]
        
        # Get common values
        cursor.execute(f"""
            SELECT {column_name}, COUNT(*) as count 
            FROM {table_name} 
            WHERE {column_name} IS NOT NULL 
            GROUP BY {column_name} 
            ORDER BY count DESC 
            LIMIT 5
        """)
        common_values = {str(row[0]): row[1] for row in cursor.fetchall()}
        
        # Try to get min/max values
        min_value = None
        max_value = None
        try:
            cursor.execute(f"SELECT MIN({column_name}), MAX({column_name}) FROM {table_name}")
            min_val, max_val = cursor.fetchone()
            min_value = str(min_val) if min_val is not None else None
            max_value = str(max_val) if max_val is not None else None
        except:
            pass
        
        return {
            'nullable': null_count > 0,
            'unique_count': unique_count,
            'sample_values': sample_values,
            'common_values': common_values,
            'min_value': min_value,
            'max_value': max_value
        }
    except Exception as e:
        print(f"Error processing column {column_name}: {str(e)}")
        return {
            'nullable': True,
            'unique_count': 0,
            'sample_values': [],
            'common_values': {},
            'min_value': None,
            'max_value': None
        }

def detect_sqlite_primary_key(conn: sqlite3.Connection, table_name: str) -> str:
    """Detect primary key column(s) in SQLite table"""
    cursor = conn.cursor()
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns_info = cursor.fetchall()
    
    primary_keys = []
    for col_info in columns_info:
        if col_info[5] == 1:  # col_info[5] is pk flag
            primary_keys.append(col_info[1])
    
    return ', '.join(primary_keys) if primary_keys else None

def detect_sqlite_phi(columns: List[str]) -> bool:
    """Detect if table contains PHI based on column names"""
    phi_indicators = ['ssn', 'social_security', 'passport', 'driver_license', 'birthdate', 'dob', 'phone', 'email']
    for col in columns:
        if any(indicator in col.lower() for indicator in phi_indicators):
            return True
    return False

def extract_metadata(database_path: str, use_ai_descriptions: bool = False, use_ai_hipaa: bool = False, progress_callback=None) -> List[Dict[str, Any]]:
    """Extract metadata from SQLite database with progress tracking"""
    return scan_sqlite_database(database_path, use_ai_descriptions, use_ai_hipaa, progress_callback)


def scan_sqlite_database(database_path: str, use_ai_descriptions: bool = False, use_ai_hipaa: bool = False, progress_callback=None) -> List[Dict[str, Any]]:
    """Scan SQLite database and extract detailed metadata"""
    if not Path(database_path).exists():
        raise FileNotFoundError(f"SQLite database does not exist: {database_path}")
    
    metadata = []
    
    try:
        conn = sqlite3.connect(database_path)
        cursor = conn.cursor()
        
        # Get all tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        tables = cursor.fetchall()
        
        for table_tuple in tables:
            table_name = table_tuple[0]
            print(f"Processing table: {table_name}")
            
            try:
                # Get table info
                cursor.execute(f"PRAGMA table_info({table_name})")
                columns_info = cursor.fetchall()
                
                # Get row count
                cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
                row_count = cursor.fetchone()[0]
                
                # Extract column names
                column_names = [col_info[1] for col_info in columns_info]
                
                # Detect HIPAA columns - use AI if enabled, otherwise use traditional method
                if use_ai_hipaa:
                    has_phi = False
                    print(f"Using AI HIPAA detection for table {table_name}...")
                else:
                    has_phi = detect_sqlite_phi(column_names)

                table_metadata = {
                    'table_name': table_name,
                    'source_type': 'SQLite',
                    'row_count': row_count,
                    'primary_key': detect_sqlite_primary_key(conn, table_name),
                    'has_phi': has_phi,
                    'columns': []
                }
                
                # Process each column
                for col_info in columns_info:
                    column_name = col_info[1]
                    data_type = col_info[2]
                    not_null = col_info[3]
                    
                    stats = get_sqlite_column_stats(conn, table_name, column_name)
                    
                    # Generate AI description if enabled
                    description = ''
                    if use_ai_descriptions:
                        try:
                            from app import generate_column_description_with_ai
                            ai_description = generate_column_description_with_ai(
                                column_name, 
                                data_type, 
                                stats['sample_values']
                            )
                            if ai_description:
                                description = ai_description
                                print(f"Generated AI description for {column_name}: {description}")
                        except Exception as e:
                            print(f"Failed to generate AI description for {column_name}: {str(e)}")
                    
                    # Check for HIPAA using AI if enabled
                    if use_ai_hipaa:
                        try:
                            from app import detect_hipaa_with_ai
                            is_hipaa = detect_hipaa_with_ai(
                                column_name,
                                data_type,
                                stats['sample_values']
                            )
                            if is_hipaa:
                                has_phi = True
                                print(f"AI detected HIPAA in column {column_name}")
                        except Exception as e:
                            print(f"Failed to detect HIPAA for {column_name}: {str(e)}")
                    
                    column_metadata = {
                        'column_name': column_name,
                        'data_type': data_type,
                        'description': description,
                        'nullable': not not_null,  # SQLite not_null is 0 for nullable, 1 for not null
                        'unique_count': stats['unique_count'],
                        'sample_values': str(stats['sample_values']),
                        'min_value': stats['min_value'],
                        'max_value': stats['max_value'],
                        'common_values': str(stats['common_values'])
                    }
                    table_metadata['columns'].append(column_metadata)
                
                # Update the table metadata with final HIPAA status
                table_metadata['has_phi'] = has_phi
                
                metadata.append(table_metadata)
                print(f"Successfully processed table: {table_name}")
                
            except Exception as e:
                print(f"Error processing table {table_name}: {str(e)}")
                continue
        
        conn.close()
        
    except Exception as e:
        print(f"Error connecting to SQLite database: {str(e)}")
        raise
    
    if not metadata:
        raise Exception("No valid tables were processed from SQLite database")
    
    return metadata