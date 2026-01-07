# xlsx_scanner.py
import pandas as pd
from pathlib import Path
import json
import numpy as np
from datetime import datetime, date


def serialize_for_json(obj):
    """Convert objects to JSON-serializable format"""
    if pd.isna(obj):
        return None
    elif isinstance(obj, (datetime, date)):
        return obj.isoformat()
    elif isinstance(obj, np.integer):
        return int(obj)
    elif isinstance(obj, np.floating):
        return float(obj)
    elif isinstance(obj, np.ndarray):
        return obj.tolist()
    else:
        return obj


def safe_json_dumps(obj):
    """Safely convert object to JSON string"""
    try:
        # Convert values to serializable format
        if isinstance(obj, list):
            serializable = [serialize_for_json(item) for item in obj]
        elif isinstance(obj, dict):
            serializable = {str(serialize_for_json(k)): serialize_for_json(v) for k, v in obj.items()}
        else:
            serializable = serialize_for_json(obj)
        return json.dumps(serializable)
    except Exception as e:
        print(f"JSON serialization error: {e}")
        return json.dumps([])


def extract_metadata(xlsx_path, use_ai_descriptions=False, use_ai_hipaa=False, progress_callback=None):
    """Extract metadata from XLSX workbook with progress tracking (returns metadata for saving)"""
    # For XLSX, we need a different approach since it saves directly to database  
    # This function will be called by Celery tasks
    print(f"🔍 XLSX extract_metadata called with AI descriptions: {use_ai_descriptions}, AI HIPAA: {use_ai_hipaa}")
    import database as db
    
    # Get project info - we'll need to modify this to work with Celery
    # For now, we'll return the metadata instead of saving directly
    metadata = []
    
    try:
        if not Path(xlsx_path).exists():
            raise FileNotFoundError(f"XLSX file does not exist: {xlsx_path}")
        
        # Read all sheets
        excel_file = pd.ExcelFile(xlsx_path)
        sheet_names = excel_file.sheet_names
        total_sheets = len(sheet_names)
        
        print(f"📊 Found {total_sheets} worksheets to process in {xlsx_path}")
        
        for index, sheet_name in enumerate(sheet_names, 1):
            if progress_callback:
                progress_callback(
                    current=index-1,
                    total=total_sheets,
                    status=f"Processing worksheet {sheet_name}..."
                )
            
            try:
                df = pd.read_excel(xlsx_path, sheet_name=sheet_name)
                
                if df.empty:
                    print(f"Warning: Worksheet {sheet_name} is empty")
                    continue
                
                # Process the worksheet similar to CSV processing
                # Create table metadata structure
                table_metadata = {
                    'table_name': sheet_name,
                    'source_type': 'XLSX',
                    'row_count': len(df),
                    'primary_key': None,  # Could add PK detection
                    'has_phi': False,
                    'columns': []
                }
                
                # Process columns
                total_columns = len(df.columns)
                for col_index, column in enumerate(df.columns, 1):
                    if progress_callback:
                        progress_callback(
                            current=index-1,
                            total=total_sheets,
                            status=f"Processing worksheet {sheet_name}, column {col_index}/{total_columns}: {column}"
                        )
                    
                    # Get sample values for AI processing
                    sample_values = df[column].dropna().head(5).tolist()
                    
                    # Generate AI description if enabled
                    description = ''
                    if use_ai_descriptions:
                        try:
                            print(f"  - Generating AI description for {column}...")
                            from celery_tasks import generate_column_description_with_ai
                            ai_description = generate_column_description_with_ai(
                                str(column), 
                                str(df[column].dtype), 
                                sample_values
                            )
                            if ai_description:
                                description = ai_description
                                print(f"  - AI description generated: {description}")
                        except Exception as e:
                            print(f"  - Failed to generate AI description for {column}: {str(e)}")

                    # Check for PHI/HIPAA using AI if enabled
                    has_phi = False
                    if use_ai_hipaa:
                        try:
                            print(f"  - Checking HIPAA sensitivity for {column}...")
                            from celery_tasks import detect_hipaa_with_ai
                            has_phi = detect_hipaa_with_ai(
                                str(column),
                                str(df[column].dtype),
                                sample_values
                            )
                            if has_phi:
                                print(f"  - PHI detected in {column}")
                                table_metadata['has_phi'] = True
                        except Exception as e:
                            print(f"  - Failed to check HIPAA for {column}: {str(e)}")
                    
                    # Get column statistics
                    column_metadata = {
                        'column_name': str(column),
                        'data_type': str(df[column].dtype),
                        'description': description,
                        'nullable': df[column].isnull().any(),
                        'unique_count': df[column].nunique(),
                        'sample_values': str(sample_values),
                        'min_value': None,
                        'max_value': None,
                        'common_values': str({}),
                        'has_phi': has_phi
                    }
                    table_metadata['columns'].append(column_metadata)
                
                metadata.append(table_metadata)
                print(f"✅ Processed worksheet {index} of {total_sheets}: {sheet_name}")
                
            except Exception as e:
                print(f"❌ Error processing worksheet {sheet_name}: {str(e)}")
                continue
        
        return metadata
        
    except Exception as e:
        print(f"Error processing XLSX file: {str(e)}")
        raise


def scan_xlsx_workbook(xlsx_path, project_id, db, use_ai_descriptions=False, use_ai_hipaa=False):
    """
    Scan an Excel workbook and extract metadata from all worksheets.
    Each worksheet is treated as a separate table.
    """
    from scanner import get_column_stats  # Import to reuse existing logic
    
    try:
        # Read all sheets from the Excel file
        excel_file = pd.ExcelFile(xlsx_path)
        sheet_names = excel_file.sheet_names
        
        print(f"📊 Found {len(sheet_names)} worksheets: {sheet_names}")
        
        # Process each worksheet
        for index, sheet_name in enumerate(sheet_names, 1):
            print(f"📄 Processing worksheet {index} of {len(sheet_names)}: {sheet_name}")
            
            # Read the worksheet
            df = pd.read_excel(xlsx_path, sheet_name=sheet_name)
            
            if df.empty:
                print(f"Worksheet {sheet_name} is empty, skipping...")
                continue
            
            # Clean column names - handle potential missing/NaN values
            df.columns = [str(col).strip() if pd.notna(col) else f'Column_{i}' for i, col in enumerate(df.columns)]
            
            # Store table metadata
            table_name = sheet_name
            row_count = len(df)
            
            # Detect HIPAA columns - use AI if enabled, otherwise use traditional method
            phi_columns = []  # Initialize phi_columns to avoid variable scope issues
            if use_ai_hipaa:
                has_phi = False
                print(f"Using AI HIPAA detection for worksheet {table_name}...")
            else:
                phi_columns = detect_phi_columns(df.columns.tolist())
                has_phi = bool(phi_columns)
                if phi_columns:
                    print(f"  - PHI detected in columns: {phi_columns}")
            
            # Insert table metadata (will be updated with final HIPAA status later)
            cursor = db.execute('''
                INSERT OR REPLACE INTO tables_metadata 
                (project_id, table_name, description, row_count, has_phi, source_type)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (project_id, table_name, f"Worksheet from Excel file", 
                  row_count, has_phi, 'XLSX'))
            
            table_id = cursor.lastrowid
            
            print(f"  📋 {row_count} rows, {len(df.columns)} columns")
            if phi_columns and not use_ai_hipaa:
                print(f"  🔒 PHI detected in columns: {phi_columns}")
            
            # Process each column
            for column_name in df.columns:
                try:
                    # Get column statistics
                    stats = get_column_stats(df, column_name)
                    
                    # Determine data type
                    dtype = str(df[column_name].dtype)
                    if dtype.startswith('int'):
                        data_type = 'INTEGER'
                    elif dtype.startswith('float'):
                        data_type = 'REAL'
                    elif dtype == 'bool':
                        data_type = 'BOOLEAN'
                    elif dtype.startswith('datetime'):
                        data_type = 'DATETIME'
                    else:
                        data_type = 'TEXT'
                    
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
                    
                    # Insert column metadata with safe JSON serialization
                    db.execute('''
                        INSERT OR REPLACE INTO columns_metadata 
                        (table_id, column_name, data_type, description, nullable, 
                         unique_count, sample_values, common_values, min_value, max_value)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (table_id, column_name, data_type, description,
                          stats['nullable'], stats['unique_count'],
                          safe_json_dumps(stats['sample_values']), 
                          safe_json_dumps(stats['common_values']),
                          serialize_for_json(stats['min_value']), 
                          serialize_for_json(stats['max_value'])))
                    
                    # Store value metadata for categorical columns
                    if stats['common_values'] and len(stats['common_values']) <= 50:
                        for value, count in stats['common_values'].items():
                            db.execute('''
                                INSERT OR REPLACE INTO value_metadata 
                                (table_id, column_name, value, frequency, description)
                                VALUES (?, ?, ?, ?, ?)
                            ''', (table_id, column_name, str(value), count, ''))
                
                except Exception as e:
                    print(f"Error processing column {column_name} in {sheet_name}: {str(e)}")
                    continue
            
            # Update the table metadata with final HIPAA status if AI was used
            if use_ai_hipaa:
                db.execute('''
                    UPDATE tables_metadata SET has_phi = ? WHERE id = ?
                ''', (has_phi, table_id))
        
        print(f"🎉 Successfully scanned Excel workbook: {xlsx_path} ({len(sheet_names)} worksheets processed)")
        return True
        
    except Exception as e:
        print(f"Error scanning Excel workbook {xlsx_path}: {str(e)}")
        return False


def detect_phi_columns(columns):
    """Detect columns that might contain PHI"""
    phi_indicators = ['ssn', 'passport', 'driver_license', 'birthdate', 'dob', 'birth_date']
    phi_columns = []
    
    for col in columns:
        col_lower = col.lower()
        if any(indicator in col_lower for indicator in phi_indicators):
            phi_columns.append(col)
    
    return phi_columns