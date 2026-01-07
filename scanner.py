# scanner.py
import pandas as pd
from pathlib import Path
from projects import project_manager
from sqlite_scanner import scan_sqlite_database
import json

SYNTHEA_PATH = "data/synthea"
SAMPLE_ROWS = 1000  # Number of rows to sample for statistics


def get_column_stats(df, column_name):
    """Calculate detailed statistics for a column"""
    column = df[column_name]
    try:
        # Handle empty columns
        if len(column.dropna()) == 0:
            return {
                'nullable': True,
                'unique_count': 0,
                'sample_values': [],
                'common_values': {},
                'min_value': None,
                'max_value': None
            }

        # Get sample values safely
        sample_size = min(5, len(column.dropna()))
        sample_values = column.dropna().head(sample_size).tolist() if sample_size > 0 else []

        stats = {
            'nullable': column.isnull().any(),
            'unique_count': column.nunique(),
            'sample_values': sample_values,
            'common_values': column.value_counts().head(5).to_dict()
        }

        # Try to get min/max for numeric and datetime columns
        try:
            stats['min_value'] = str(column.min()) if not column.empty else None
            stats['max_value'] = str(column.max()) if not column.empty else None
        except:
            stats['min_value'] = None
            stats['max_value'] = None

        return stats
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


def detect_primary_key(df):
    """Attempt to detect primary key column(s)"""
    for col in df.columns:
        if df[col].nunique() == len(df) and not df[col].isnull().any():
            return col
    return None


def extract_metadata(folder_path, use_ai_descriptions=False, use_ai_hipaa=False, progress_callback=None):
    """Extract metadata from CSV folder with progress tracking"""
    return scan_csv_folder(folder_path, use_ai_descriptions, use_ai_hipaa, progress_callback)


def scan_csv_folder(folder_path, use_ai_descriptions=False, use_ai_hipaa=False, progress_callback=None):
    """Scan CSV files in a folder and extract detailed metadata"""
    metadata = []
    folder = Path(folder_path)

    if not folder.exists():
        raise FileNotFoundError(f"Directory {folder_path} does not exist")

    csv_files = list(folder.glob('*.csv'))
    total_files = len(csv_files)
    print(f"📊 Found {total_files} CSV files to process in {folder_path}")

    for index, csv_file in enumerate(csv_files, 1):
        try:
            print(f"📁 Processing table {index} of {total_files}: {csv_file.name}...")
            
            # Update progress if callback provided
            if progress_callback:
                progress_callback(
                    current=index-1,
                    total=total_files,
                    status=f"Processing table {csv_file.name}..."
                )

            # Read the CSV file
            df = pd.read_csv(csv_file)

            # Handle empty dataframes
            if df.empty:
                print(f"Warning: {csv_file.name} is empty")
                table_metadata = {
                    'table_name': csv_file.stem,
                    'source_type': 'CSV',
                    'row_count': 0,
                    'primary_key': None,
                    'has_phi': False,
                    'columns': []
                }
            else:
                # Sample the dataframe for large files
                if len(df) > SAMPLE_ROWS:
                    df_sample = df.sample(n=SAMPLE_ROWS)
                else:
                    df_sample = df

                # Detect HIPAA columns - use AI if enabled, otherwise use traditional method
                has_phi = False
                if use_ai_hipaa:
                    print(f"Using AI HIPAA detection for table {csv_file.stem}...")
                else:
                    # Traditional HIPAA detection
                    has_phi = any(col.lower() in ['ssn', 'passport', 'driver_license', 'birthdate']
                                 for col in df.columns)

                table_metadata = {
                    'table_name': csv_file.stem,
                    'source_type': 'CSV',
                    'row_count': len(df),
                    'primary_key': detect_primary_key(df),
                    'has_phi': has_phi,
                    'columns': []
                }

                total_columns = len(df.columns)
                print(f"  📋 Found {total_columns} columns, processing metadata...")
                
                for col_index, column in enumerate(df.columns, 1):
                    print(f"  🔍 Processing column {col_index} of {total_columns}: {column}")
                    stats = get_column_stats(df_sample, column)

                    # Generate AI description if enabled
                    description = ''
                    if use_ai_descriptions:
                        try:
                            print(f"  - Generating AI description for {column}...")
                            from celery_tasks import generate_column_description_with_ai
                            ai_description = generate_column_description_with_ai(
                                column, 
                                str(df[column].dtype), 
                                stats['sample_values']
                            )
                            if ai_description:
                                description = ai_description
                                print(f"  - AI description generated: {description}")
                        except Exception as e:
                            print(f"  - Failed to generate AI description for {column}: {str(e)}")

                    # Check for HIPAA using AI if enabled
                    if use_ai_hipaa:
                        try:
                            print(f"  - Checking HIPAA sensitivity for {column}...")
                            from celery_tasks import detect_hipaa_with_ai
                            is_hipaa = detect_hipaa_with_ai(
                                column,
                                str(df[column].dtype),
                                stats['sample_values']
                            )
                            if is_hipaa:
                                has_phi = True
                                print(f"  - AI detected HIPAA in column {column}")
                        except Exception as e:
                            print(f"  - Failed to detect HIPAA for {column}: {str(e)}")

                    column_metadata = {
                        'column_name': column,
                        'data_type': str(df[column].dtype),
                        'description': description,
                        'nullable': stats['nullable'],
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
            print(f"✅ Table {index} of {total_files} completed: {csv_file.name} ({len(table_metadata['columns'])} columns, {table_metadata['row_count']} rows)")

        except Exception as e:
            print(f"❌ Error processing table {index} of {total_files}: {csv_file.name} - {str(e)}")
            continue

    if not metadata:
        raise Exception("No valid CSV files were processed")

    print(f"🎉 Successfully scanned {len(metadata)} CSV files from {folder_path}")
    return metadata


def scan_synthea_folder():
    """Scan the Synthea CSV files and extract detailed metadata (legacy function)"""
    return scan_csv_folder(SYNTHEA_PATH, False, False)


def scan_project(project_name):
    """Scan a project based on its configuration"""
    import database as db
    
    # Get project from database instead of project_manager
    project = db.get_project_by_name(project_name)
    if not project:
        raise Exception(f"Project '{project_name}' not found")
    
    config = json.loads(project['config']) if isinstance(project['config'], str) else project['config']
    use_ai_descriptions = config.get('use_ai_descriptions', False)
    use_ai_hipaa = config.get('use_ai_hipaa', False)
    
    if project['source_type'] == 'csv':
        return scan_csv_folder(config['path'], use_ai_descriptions, use_ai_hipaa)
    elif project['source_type'] == 'sqlite':
        return scan_sqlite_database(config['database_path'], use_ai_descriptions, use_ai_hipaa)
    elif project['source_type'] == 'xlsx':
        from xlsx_scanner import scan_xlsx_workbook
        # For XLSX, we scan directly into the database rather than returning metadata
        conn = db.get_connection()
        success = scan_xlsx_workbook(config['file_path'], project['id'], conn, use_ai_descriptions, use_ai_hipaa)
        conn.commit()
        conn.close()
        if success:
            return {'message': 'XLSX scan completed successfully'}  # Return a success message
        else:
            raise Exception("Failed to scan XLSX workbook")
    else:
        raise Exception(f"Unsupported source type: {project['source_type']}")