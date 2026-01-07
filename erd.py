# erd.py
import pandas as pd
from pathlib import Path
from scanner import SYNTHEA_PATH
import database as db
import json
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parent


def resolve_storage_path(raw_path):
    """Resolve project data paths saved with container-style prefixes."""
    if not raw_path:
        default_path = PROJECT_ROOT / 'data'
        if not default_path.exists():
            raise FileNotFoundError("Default data directory not found")
        return default_path

    normalized = str(raw_path).strip().replace('\\', '/').strip()
    candidates = []

    # Raw path as-is
    candidates.append(normalized)

    # Remove leading slash
    if normalized.startswith('/'):
        candidates.append(normalized.lstrip('/'))

    # Strip Docker '/app/' prefix
    if normalized.startswith('/app/'):
        candidates.append(normalized[len('/app/'):])

    # If only folder name, search under data/
    if '/' not in normalized:
        candidates.append(f"data/{normalized}")

    for candidate in candidates:
        candidate_path = Path(candidate)
        if not candidate_path.is_absolute():
            candidate_path = PROJECT_ROOT / candidate_path
        if candidate_path.exists():
            return candidate_path

    raise FileNotFoundError(f"Resolved path not found for {raw_path}")


def analyze_relationships(project_id):
    """Analyze relationships between tables using multiple strategies"""
    # Get project information
    project = db.get_project_by_id(project_id)
    if not project:
        raise Exception(f"Project {project_id} not found")
    
    project_config = json.loads(project['config'])
    base_path = None
    database_path = None

    if project['source_type'] == 'csv':
        try:
            base_path = resolve_storage_path(project_config.get('path'))
        except FileNotFoundError as exc:
            print(f"Warning: {exc}. Relationships will be limited to metadata only.")
    elif project['source_type'] == 'sqlite':
        raw_db_path = project_config.get('database_path')
        if raw_db_path:
            try:
                database_path = resolve_storage_path(raw_db_path)
            except FileNotFoundError as exc:
                print(f"Warning: {exc}. Relationships will be limited.")

    relationships = []
    tables = {}

    print("Loading and analyzing tables...")

    # Get metadata for this project
    metadata, _ = db.get_all_metadata(project_id)
    
    # First pass: Load tables and identify common columns
    for table_name, table_info in metadata.items():
        print(f"Loading {table_name}")
        
        # Load data based on source type
        if project['source_type'] == 'csv':
            if not base_path:
                continue
            csv_path = base_path / f"{table_name}.csv"
            if not csv_path.exists():
                print(f"Warning: CSV not found for table {table_name} at {csv_path}. Skipping data analysis.")
                continue
            df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            if not database_path:
                continue
            conn = sqlite3.connect(database_path)
            try:
                df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
            finally:
                conn.close()
        else:
            continue
        
        # Store both original and lowercase column names
        tables[table_name] = {
            'df': df,
            'columns': df.columns.tolist(),
            'columns_lower': set(col.lower() for col in df.columns)
        }

    # Define relationship patterns to check
    key_patterns = {
        'patient': ['patient', 'patientid', 'patient_id'],
        'encounter': ['encounter', 'encounterid', 'encounter_id', 'appointmentid'],
        'provider': ['provider', 'providerid', 'provider_id', 'supervisingproviderid', 'referringproviderid'],
        'organization': ['organization', 'organizationid', 'organization_id', 'departmentid'],
        'payer': ['payer', 'payerid', 'payer_id', 'primarypatientinsuranceid', 'secondarypatientinsuranceid'],
        'claim': ['claim', 'claimid', 'claim_id']
    }

    print("\nAnalyzing relationships...")

    # Second pass: Find relationships based on ID columns and data overlap
    for table_name, table_info in tables.items():
        df = table_info['df']

        # Check each column for potential relationships
        for col in df.columns:
            col_lower = col.lower()

            # Skip if this is likely a primary key of the current table
            if col_lower == 'id':
                continue

            # Check for known relationship patterns
            for entity_type, patterns in key_patterns.items():
                if any(pattern in col_lower for pattern in patterns):
                    # Look for corresponding tables
                    for ref_table, ref_info in tables.items():
                        if ref_table != table_name:
                            # Check if reference table has an ID column
                            if 'id' in ref_info['columns_lower']:
                                print(f"Found potential relationship: {table_name}.{col} -> {ref_table}.id")
                                relationships.append({
                                    'from': table_name,
                                    'to': ref_table,
                                    'type': f"references ({entity_type})"
                                })
                                break

    return relationships


def clean_identifier(identifier):
    """Clean identifier for Mermaid compatibility"""
    import re
    # Replace spaces and special characters with underscores
    cleaned = re.sub(r'[^a-zA-Z0-9_]', '_', str(identifier))
    # Ensure it doesn't start with a number
    if cleaned and cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    return cleaned or "unknown"


def clean_data_type_for_mermaid(data_type):
    """Clean and simplify data types for Mermaid ERD"""
    if not data_type:
        return "TEXT"
    
    data_type_str = str(data_type).upper()
    
    # Map common data types to Mermaid-friendly versions
    type_mapping = {
        'VARCHAR': 'TEXT',
        'CHAR': 'TEXT', 
        'NVARCHAR': 'TEXT',
        'NCHAR': 'TEXT',
        'CLOB': 'TEXT',
        'BLOB': 'BINARY',
        'LONGTEXT': 'TEXT',
        'MEDIUMTEXT': 'TEXT',
        'TINYTEXT': 'TEXT',
        'INT64': 'INTEGER',
        'FLOAT64': 'REAL',
        'DATETIME': 'DATE',
        'TIMESTAMP': 'DATE',
        'BOOLEAN': 'BOOL'
    }
    
    # Extract base type (remove size specifications like VARCHAR(255))
    import re
    base_type = re.sub(r'\([^)]*\)', '', data_type_str).strip()
    
    # Map to cleaner type or return original
    return type_mapping.get(base_type, base_type)


def generate_mermaid_erd(project_id):
    """Generate Mermaid ERD diagram code"""
    print("Starting ERD generation...")

    # Get metadata from database for specific project
    metadata, _ = db.get_all_metadata(project_id)

    # Start Mermaid diagram
    mermaid_code = ["erDiagram"]

    # Add tables and their columns
    for table_name, table_info in metadata.items():
        # Clean table name for Mermaid
        clean_table_name = clean_identifier(table_name)
        mermaid_code.append(f"    {clean_table_name} {{")

        # Add columns
        for column in table_info['columns']:
            # Clean column name and data type for Mermaid
            clean_column_name = clean_identifier(column['name'])
            clean_data_type = clean_data_type_for_mermaid(column['type'])
            
            # Mark primary keys
            if column['name'].lower() == 'id' or column['name'].lower().endswith('_id'):
                mermaid_code.append(f"        {clean_column_name} {clean_data_type} PK")
            else:
                mermaid_code.append(f"        {clean_column_name} {clean_data_type}")

        mermaid_code.append("    }")

    # Add relationships
    relationships = analyze_relationships(project_id)

    for rel in relationships:
        # Use different arrow types based on relationship analysis
        arrow = "||--o{"  # Default to one-to-many
        clean_from = clean_identifier(rel['from'])
        clean_to = clean_identifier(rel['to'])
        clean_type = rel['type'].replace('"', "'")  # Replace quotes to avoid syntax issues
        rel_string = f"    {clean_from} {arrow} {clean_to} : \"{clean_type}\""
        mermaid_code.append(rel_string)

    final_code = "\n".join(mermaid_code)
    print("ERD generation completed")

    return final_code