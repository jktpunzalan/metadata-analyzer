# scanner_local.py - Scanner with AI-powered metadata generation
import pandas as pd
from pathlib import Path
import json
import database as db
from ai_helper import is_ai_available, generate_column_description, detect_phi_column, generate_table_description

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

def scan_csv_directory(folder_path, project_id):
    """Scan CSV files in a folder and save metadata to database"""
    folder = Path(folder_path)
    
    if not folder.exists():
        raise FileNotFoundError(f"Directory {folder_path} does not exist")
    
    csv_files = list(folder.glob('*.csv'))
    total_files = len(csv_files)
    print(f"Found {total_files} CSV files to process in {folder_path}")
    
    # Clear existing metadata for this project
    db.clear_project_metadata(project_id)
    
    for index, csv_file in enumerate(csv_files, 1):
        try:
            print(f"Processing table {index} of {total_files}: {csv_file.name}...")

            # Read the CSV file
            df = pd.read_csv(csv_file)
            row_count = len(df)
            columns = list(df.columns)

            if row_count == 0:
                print(f"Warning: {csv_file.name} has no data rows. Generating metadata from headers only.")

            # Sample the dataframe for large files (will be empty if df is empty)
            if row_count > SAMPLE_ROWS:
                df_sample = df.sample(n=SAMPLE_ROWS)
            else:
                df_sample = df

            # Detect PHI columns (simple check or AI-powered)
            phi_columns = ['ssn', 'social_security', 'passport', 'driver_license',
                          'drivers_license', 'birthdate', 'date_of_birth', 'dob']
            has_phi = any(col.lower() in phi_columns or
                         any(phi in col.lower() for phi in phi_columns)
                         for col in columns)

            # Generate AI table description if available
            table_description = ''
            if is_ai_available() and columns:
                print(f"  Generating AI description for table {csv_file.stem}...")
                ai_desc = generate_table_description(csv_file.stem, columns)
                if ai_desc:
                    table_description = ai_desc
                    print(f"  ✓ AI description generated")

            # Save table metadata
            table_id = db.save_table_metadata(
                project_id=project_id,
                table_name=csv_file.stem,
                row_count=row_count,
                source_type='CSV',
                has_phi=has_phi,
                description=table_description
            )

            total_columns = len(columns)
            if total_columns == 0:
                print(f"  No columns found in {csv_file.name}, skipping column metadata")
                continue

            print(f"  Found {total_columns} columns, processing metadata...")

            primary_key_column = detect_primary_key(df) if row_count > 0 else None

            for col_index, column in enumerate(columns, 1):
                print(f"  Processing column {col_index} of {total_columns}: {column}")
                stats = get_column_stats(df_sample, column)

                # Generate AI column description if available
                col_description = ''
                if is_ai_available() and stats['sample_values']:
                    print(f"    Generating AI description...")
                    ai_desc = generate_column_description(
                        column_name=column,
                        data_type=str(df[column].dtype),
                        sample_values=stats['sample_values']
                    )
                    if ai_desc:
                        col_description = ai_desc
                        print(f"    ✓ AI description generated")

                # AI-powered PHI detection if available
                is_phi = False
                if is_ai_available() and stats['sample_values']:
                    is_phi = detect_phi_column(
                        column_name=column,
                        data_type=str(df[column].dtype),
                        sample_values=stats['sample_values']
                    )

                # Save column metadata
                db.save_column_metadata(
                    table_id=table_id,
                    column_name=column,
                    data_type=str(df[column].dtype),
                    description=col_description,
                    nullable=stats['nullable'],
                    unique_count=stats['unique_count'],
                    sample_values=str(stats['sample_values']),
                    min_value=stats['min_value'],
                    max_value=stats['max_value'],
                    common_values=str(stats['common_values']),
                    is_primary_key=(column == primary_key_column),
                    is_phi=is_phi
                )

                # Save value metadata for categorical columns with few unique values
                if stats['unique_count'] > 0 and stats['unique_count'] <= 20 and row_count > 0:
                    value_counts = df[column].value_counts()
                    for value, count in value_counts.items():
                        if pd.notna(value):  # Skip NaN values
                            db.save_value_metadata(
                                table_id=table_id,
                                column_name=column,
                                value=str(value),
                                frequency=int(count),
                                description=''  # Empty description initially
                            )

            print(f"Completed: {csv_file.name} ({total_columns} columns, {row_count} rows)")

        except Exception as e:
            print(f"Error processing {csv_file.name}: {str(e)}")
            continue
    
    print(f"Successfully scanned {len(csv_files)} CSV files from {folder_path}")
    return True

def scan_synthea_folder(project_id):
    """Scan the default Synthea CSV files"""
    return scan_csv_directory(SYNTHEA_PATH, project_id)
