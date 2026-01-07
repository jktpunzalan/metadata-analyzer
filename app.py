# app.py
from flask import Flask, render_template, request, jsonify, session, send_file
from pathlib import Path
import database as db
import scanner
from erd import generate_mermaid_erd
import pandas as pd
import sqlite3
import os
import json
import requests
from datetime import datetime
from projects import project_manager
from celery_app import celery
from celery_tasks import scan_project_with_ai
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.charts import barcharts
from reportlab.graphics import renderPDF
import tempfile
import uuid

DEFAULT_AI_BASE_URL = os.environ.get('AI_BASE_URL', 'http://localhost:11434')
DEFAULT_AI_MODEL = os.environ.get('AI_MODEL', 'llama2-chat')

app = Flask(__name__)
app.secret_key = 'your-secret-key-here'  # Change this in production


def initialize_database():
    """Initialize database if it doesn't exist or verify its structure"""
    if not os.path.exists(db.DB_PATH):
        print("Creating new database...")
        db.init_db()
    elif not db.verify_tables():
        print("Reinitializing database due to missing tables...")
        # Backup existing database
        if os.path.exists(db.DB_PATH):
            backup_path = f"{db.DB_PATH}.backup"
            os.rename(db.DB_PATH, backup_path)
            print(f"Created backup at {backup_path}")
        db.init_db()
    else:
        print("Database structure verified")


def get_project_context():
    """Ensure database exists and return (projects, current_project)."""
    if not db.ensure_database():
        raise RuntimeError("Failed to initialize database")

    current_project_name = session.get('current_project')
    projects = db.list_projects()

    if not projects:
        try:
            db.create_project('synthea', 'csv', json.dumps({
                'path': 'data/synthea',
                'description': 'Synthea healthcare simulation data'
            }))
            projects = db.list_projects()
            current_project_name = 'synthea'
            session['current_project'] = current_project_name
        except Exception as exc:
            raise RuntimeError(f"Failed to create default project: {exc}")

    current_project = None
    if current_project_name:
        current_project = next((p for p in projects if p['name'] == current_project_name), None)

    if not current_project and projects:
        current_project = projects[0]
        session['current_project'] = current_project['name']

    if not current_project:
        raise RuntimeError("No project available")

    return projects, current_project


@app.route('/')
def home():
    """Home dashboard showing all projects and their overview"""
    try:
        projects, current_project = get_project_context()

        # Get statistics for all projects and group tables under projects
        total_tables = 0
        total_columns = 0
        total_rows = 0
        projects_with_tables = []
        
        for project in projects:
            # Get project metadata
            metadata, _ = db.get_all_metadata(project['id'])
            project_table_count = len(metadata)
            project['table_count'] = project_table_count
            total_tables += project_table_count
            
            # Build project with its tables
            project_tables = []
            project_total_columns = 0
            project_total_rows = 0
            
            # Get detailed table information for this project
            for table_name, table_data in metadata.items():
                column_count = len(table_data['columns'])
                row_count = table_data.get('row_count', 0)
                
                project_total_columns += column_count
                project_total_rows += row_count
                total_columns += column_count
                total_rows += row_count
                
                project_tables.append({
                    'table_name': table_name,
                    'table_id': table_data.get('id', 0),
                    'description': table_data.get('description', ''),
                    'column_count': column_count,
                    'row_count': row_count,
                    'has_phi': table_data.get('has_phi', False)
                })
            
            # Add project with its tables to the list
            projects_with_tables.append({
                'id': project['id'],
                'name': project['name'],
                'description': project.get('description', ''),
                'source_type': project['source_type'],
                'tables': project_tables,
                'total_columns': project_total_columns,
                'total_rows': project_total_rows
            })
        
        return render_template('home.html', 
                             projects=projects,
                             current_project=current_project,
                             projects_with_tables=projects_with_tables,
                             total_tables=total_tables,
                             total_columns=total_columns,
                             total_rows=total_rows)
    except Exception as e:
        print(f"Error in home route: {str(e)}")
        return str(e), 500


@app.route('/table-view')
def table_view():
    """Table view (original index page)"""
    try:
        projects, current_project = get_project_context()
        metadata_dict, no_data = db.get_all_metadata(current_project['id'])

        metadata_with_names = []
        for table_name, table_data in metadata_dict.items():
            table_entry = dict(table_data)
            table_entry['table_name'] = table_name
            metadata_with_names.append(table_entry)

        return render_template('index.html',
                             metadata=metadata_with_names,
                             no_data=no_data,
                             projects=projects,
                             current_project=current_project,
                             tables=metadata_with_names)
    except Exception as e:
        print(f"Error in table_view route: {str(e)}")
        return str(e), 500


@app.route('/scan', methods=['POST'])
def scan():
    if not db.ensure_database():
        return jsonify({'error': 'Database initialization failed'}), 500

    try:
        # Get current project from session
        current_project_name = session.get('current_project')
        if not current_project_name:
            return jsonify({'error': 'No project selected'}), 400
        
        project = db.get_project_by_name(current_project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        # Get AI configuration from project config
        config = json.loads(project['config'])
        use_ai_descriptions = config.get('use_ai_descriptions', False)
        use_ai_hipaa = config.get('use_ai_hipaa', False)
        
        print(f"Starting background scan for project: {current_project_name}")
        print(f"AI Descriptions: {use_ai_descriptions}, AI HIPAA: {use_ai_hipaa}")
        
        # Start background task
        task = scan_project_with_ai.delay(project['id'], use_ai_descriptions, use_ai_hipaa)
        
        # Store task ID in session for tracking
        session[f'scan_task_{project["id"]}'] = task.id
        
        return jsonify({
            'message': 'Scan started in background',
            'task_id': task.id,
            'project_name': current_project_name
        })
        
    except Exception as e:
        print(f"Error starting scan: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/scan-status/<project_name>')
def get_scan_status(project_name):
    """Get the current scan status for a project using Celery task tracking"""
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        project = db.get_project_by_name(project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        # Check if there's an active task for this project
        task_id = session.get(f'scan_task_{project["id"]}')
        
        if task_id:
            # Get task status from Celery
            task = celery.AsyncResult(task_id)
            
            if task.state == 'PENDING':
                # Task is waiting to be processed
                status = {
                    'project_name': project_name,
                    'source_type': project['source_type'],
                    'status': 'pending',
                    'current': 0,
                    'total': 100,
                    'message': 'Scan is queued...',
                    'task_id': task_id
                }
            elif task.state == 'PROGRESS':
                # Task is currently running
                status = {
                    'project_name': project_name,
                    'source_type': project['source_type'],
                    'status': 'scanning',
                    'current': task.info.get('current', 0),
                    'total': task.info.get('total', 100),
                    'message': task.info.get('status', 'Processing...'),
                    'current_table': task.info.get('current_table', ''),
                    'current_column': task.info.get('current_column', ''),
                    'task_id': task_id
                }
            elif task.state == 'SUCCESS':
                # Task completed successfully
                result = task.info
                status = {
                    'project_name': project_name,
                    'source_type': project['source_type'],
                    'status': 'completed',
                    'current': result.get('current', 100),
                    'total': result.get('total', 100),
                    'message': result.get('status', 'Scan completed successfully'),
                    'tables_processed': result.get('tables_processed', 0),
                    'task_id': task_id
                }
                # Clear the task ID from session
                session.pop(f'scan_task_{project["id"]}', None)
            elif task.state == 'FAILURE':
                # Task failed
                error_info = task.info
                status = {
                    'project_name': project_name,
                    'source_type': project['source_type'],
                    'status': 'failed',
                    'current': error_info.get('current', 0),
                    'total': error_info.get('total', 100),
                    'message': error_info.get('status', 'Scan failed'),
                    'error': error_info.get('error', 'Unknown error'),
                    'task_id': task_id
                }
                # Clear the task ID from session
                session.pop(f'scan_task_{project["id"]}', None)
            else:
                # Unknown task state
                status = {
                    'project_name': project_name,
                    'source_type': project['source_type'],
                    'status': 'unknown',
                    'current': 0,
                    'total': 100,
                    'message': f'Unknown task state: {task.state}',
                    'task_id': task_id
                }
        else:
            # No active task, check if data exists in database
            metadata, no_data = db.get_all_metadata(project['id'])
            table_count = len(metadata) if metadata else 0
            
            status = {
                'project_name': project_name,
                'source_type': project['source_type'],
                'table_count': table_count,
                'has_data': not no_data,
                'status': 'completed' if table_count > 0 else 'idle',
                'message': 'Ready for scanning' if table_count == 0 else 'Data available'
            }
        
        return jsonify(status)
        
    except Exception as e:
        print(f"Error getting scan status: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/erd')
def erd():
    """Display ERD for the current project."""
    try:
        projects, current_project = get_project_context()
    except Exception as exc:
        print(f"Error preparing ERD context: {exc}")
        return render_template('erd.html',
                               mermaid_code='',
                               projects=[],
                               current_project={},
                               error=str(exc)), 500

    mermaid_code = ''
    error_message = None

    try:
        mermaid_code = generate_mermaid_erd(current_project['id'])
    except Exception as exc:
        error_message = str(exc)
        print(f"Error generating ERD: {exc}")

    return render_template('erd.html',
                           mermaid_code=mermaid_code,
                           current_project=current_project,
                           projects=projects,
                           error=error_message)


@app.route('/api/ollama-models', methods=['GET'])
def get_ollama_models():
    """Return available Ollama models from configured server."""
    try:
        response = requests.get(f"{DEFAULT_AI_BASE_URL}/api/tags", timeout=5)
        response.raise_for_status()
        data = response.json()
        models = [model.get('name') for model in data.get('models', []) if model.get('name')]
        return jsonify({
            'success': True,
            'models': models,
            'current': DEFAULT_AI_MODEL
        })
    except requests.exceptions.RequestException as exc:
        print(f"Error fetching Ollama models: {exc}")
        return jsonify({'success': False, 'error': str(exc)}), 500


@app.route('/api/ollama/test-connection', methods=['POST'])
def test_ollama_connection():
    """Test connectivity with the Ollama server."""
    try:
        response = requests.get(f"{DEFAULT_AI_BASE_URL}/api/version", timeout=5)
        response.raise_for_status()
        payload = response.json()
        return jsonify({
            'success': True,
            'message': 'Connected successfully',
            'version': payload.get('version', 'unknown')
        })
    except requests.exceptions.RequestException as exc:
        print(f"Error testing Ollama connection: {exc}")
        return jsonify({'success': False, 'error': str(exc)}), 500


@app.route('/api/ollama/save-config', methods=['POST'])
def save_ollama_config():
    """Persist Ollama configuration to a local JSON file."""
    try:
        config = request.json or {}
        config_file = 'ollama_config.json'

        with open(config_file, 'w', encoding='utf-8') as fh:
            json.dump(config, fh, indent=2)

        return jsonify({'success': True, 'message': 'Configuration saved successfully'})
    except Exception as exc:
        print(f"Error saving Ollama config: {exc}")
        return jsonify({'success': False, 'error': str(exc)}), 500


@app.route('/admin')
def admin():
    """Admin page for database management"""
    if not db.ensure_database():
        return "Failed to initialize database", 500

    try:
        # Get current project from session
        current_project_name = session.get('current_project')
        projects = db.list_projects()
        
        if not projects:
            # Create default project if none exist
            try:
                default_project_id = db.create_project('synthea', 'csv', json.dumps({
                    'path': 'data/synthea',
                    'description': 'Synthea healthcare simulation data'
                }))
                projects = db.list_projects()
                current_project_name = 'synthea'
                session['current_project'] = current_project_name
            except Exception as e:
                print(f"Error creating default project: {e}")
                return "Failed to create default project", 500
        
        # Find current project
        current_project = None
        if current_project_name:
            current_project = next((p for p in projects if p['name'] == current_project_name), None)
        
        if not current_project:
            current_project = projects[0]
            session['current_project'] = current_project['name']
        
        # Get metadata for current project and add table counts
        metadata, no_data = db.get_all_metadata(current_project['id'])
        for project in projects:
            project_metadata, _ = db.get_all_metadata(project['id'])
            project['table_count'] = len(project_metadata)
        
        return render_template('admin.html', 
                             projects=projects,
                             current_project=current_project,
                             metadata=metadata,
                             no_data=no_data)
    except Exception as e:
        print(f"Error in admin route: {str(e)}")
        return str(e), 500


@app.route('/update_description', methods=['POST'])
def update_description():
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        db.update_description(request.json)
        return jsonify({'message': 'Description updated successfully'})
    except Exception as e:
        print(f"Error updating description: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/column/<int:table_id>/<path:column_name>')
def column_details(table_id, column_name):
    try:
        if not db.ensure_database():
            return "Database not initialized", 500

        # Get column details from database
        column_info, value_info = db.get_column_details(table_id, column_name)

        # Get fresh data from CSV for analysis
        # Get current project to determine data source
        current_project_name = session.get('current_project')
        if not current_project_name:
            return "No project selected", 400
        
        project = db.get_project_by_name(current_project_name)
        if not project:
            return "Project not found", 404
        
        project_config = json.loads(project['config'])
        
        # Handle different data sources
        if project['source_type'] == 'csv':
            csv_path = Path(project_config['path']) / f"{column_info['table_name']}.csv"
            df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            # For SQLite, we need to query the database directly
            import sqlite3
            conn = sqlite3.connect(project_config['database_path'])
            df = pd.read_sql_query(f"SELECT * FROM {column_info['table_name']}", conn)
            conn.close()
        elif project['source_type'] == 'xlsx':
            # For XLSX, read the specific worksheet
            xlsx_path = project_config['file_path']
            df = pd.read_excel(xlsx_path, sheet_name=column_info['table_name'])
        else:
            return "Unsupported data source type", 400

        # Calculate value frequencies
        value_counts = df[column_name].value_counts().to_dict()

        # Update database with new frequencies
        db.update_value_frequencies(table_id, column_name, value_counts)

        # Calculate statistics
        stats = {
            'null_count': df[column_name].isnull().sum(),
            'null_percentage': (df[column_name].isnull().sum() / len(df)) * 100,
            'unique_count': df[column_name].nunique(),
            'most_common': df[column_name].mode().iloc[0] if not df[column_name].empty else None,
            'sample_values': df[column_name].sample(min(5, len(df))).tolist()
        }

        # Create frequency data for chart
        frequencies = [
            {
                'value': str(value),  # Convert all values to strings
                'count': count,
                'description': next((vi['description'] for vi in value_info if vi['value'] == str(value)), '')
            }
            for value, count in value_counts.items()
        ]

        return render_template('column_details.html',
                               column_info=column_info,
                               value_info=value_info,
                               stats=stats,
                               frequencies=frequencies)

    except Exception as e:
        print(f"Error in column_details: {str(e)}")
        return f"Error: {str(e)}", 500


@app.route('/api/value-description', methods=['POST'])
def update_value_description():
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        data = request.json
        db.update_value_description(
            data['table_id'],
            data['column_name'],
            data['value'],
            data['description']
        )
        return jsonify({'status': 'success'})
    except Exception as e:
        print(f"Error updating value description: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/download-metadata', methods=['GET'])
def download_metadata():
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        # Get current project from session
        current_project_name = session.get('current_project')
        if not current_project_name:
            return jsonify({'error': 'No project selected'}), 400
        
        project = db.get_project_by_name(current_project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        metadata, _ = db.get_all_metadata(project['id'])
        return jsonify(metadata)
    except Exception as e:
        print(f"Error downloading metadata: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/stats/<table_name>', methods=['GET'])
def table_stats(table_name):
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        # Get current project to determine data source
        current_project_name = session.get('current_project')
        if not current_project_name:
            return jsonify({'error': 'No project selected'}), 400
        
        project = db.get_project_by_name(current_project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        project_config = json.loads(project['config'])
        
        # Handle different data sources
        if project['source_type'] == 'csv':
            csv_path = Path(project_config['path']) / f"{table_name}.csv"
            df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            # For SQLite, we need to query the database directly
            import sqlite3
            conn = sqlite3.connect(project_config['database_path'])
            df = pd.read_sql_query(f"SELECT * FROM {table_name}", conn)
            conn.close()
        elif project['source_type'] == 'xlsx':
            # For XLSX, read the specific worksheet
            xlsx_path = project_config['file_path']
            df = pd.read_excel(xlsx_path, sheet_name=table_name)
        else:
            return jsonify({'error': 'Unsupported data source type'}), 400

        stats = {
            'row_count': len(df),
            'column_count': len(df.columns),
            'memory_usage': df.memory_usage(deep=True).sum() / 1024 / 1024,  # MB
            'null_counts': df.isnull().sum().to_dict(),
            'sample_rows': df.head(5).to_dict(orient='records')
        }

        return jsonify(stats)
    except Exception as e:
        print(f"Error getting table stats: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/projects', methods=['GET'])
def list_projects():
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        projects = db.list_projects()
        return jsonify(projects)
    except Exception as e:
        print(f"Error listing projects: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/projects', methods=['POST'])
def create_project():
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        data = request.json
        name = data.get('name')
        source_type = data.get('source_type')
        config = data.get('config')
        description = data.get('description', '')
        use_ai_descriptions = data.get('use_ai_descriptions', False)
        use_ai_hipaa = data.get('use_ai_hipaa', False)
        
        if not name or not source_type or not config:
            return jsonify({'error': 'Missing required fields'}), 400
        
        # Add AI options to config
        config['use_ai_descriptions'] = use_ai_descriptions
        config['use_ai_hipaa'] = use_ai_hipaa
        
        # Validate project configuration
        valid, error_msg = project_manager.validate_project_config(source_type, config)
        if not valid:
            return jsonify({'error': error_msg}), 400
        
        project_id = db.create_project(name, source_type, json.dumps(config), description)
        
        # Note: Auto-scan functionality removed - projects are created without scanning
        # Users can manually trigger scanning using the Rescan button in the admin interface
        
        return jsonify({'id': project_id, 'message': 'Database configuration saved successfully'})
    except Exception as e:
        print(f"Error creating project: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/projects/<int:project_id>', methods=['DELETE'])
def delete_project(project_id):
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        # Get project name before deletion for session cleanup
        project = db.get_project_by_id(project_id)
        project_name = project['name'] if project else None
        
        # Delete the project
        db.delete_project(project_id)
        
        # Clear session if the deleted project was the current one
        current_project = session.get('current_project')
        if current_project == project_name:
            session.pop('current_project', None)
        
        return jsonify({'message': 'Project deleted successfully'})
    except Exception as e:
        print(f"Error deleting project: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/switch-project', methods=['POST'])
def switch_project():
    try:
        data = request.json
        project_name = data.get('project_name')
        
        if not project_name:
            return jsonify({'error': 'Project name required'}), 400
        
        project = db.get_project_by_name(project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        session['current_project'] = project_name
        return jsonify({'message': 'Project switched successfully'})
    except Exception as e:
        print(f"Error switching project: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/validate-path', methods=['POST'])
def validate_path():
    """Validate if a path exists and matches expected type"""
    try:
        data = request.get_json(silent=True) or {}
        raw_path = (data.get('path') or '').strip()
        source_type = data.get('source_type')
        expected_type = data.get('type')  # legacy clients send explicit type

        if not raw_path:
            return jsonify({'valid': False, 'error': 'Path is required'})

        # Normalise path input for Windows-style selections
        normalized_path = raw_path.strip('"').strip("'").replace('\\', '/')
        if not normalized_path:
            return jsonify({'valid': False, 'error': 'Path is required'})

        path_obj = Path(normalized_path)
        app_root = Path(__file__).resolve().parent

        # Build candidate paths (absolute and relative to project/data directories)
        candidates = []
        if path_obj.is_absolute():
            candidates.append(path_obj.resolve())
        else:
            candidates.append((app_root / path_obj).resolve())
            if '/' not in normalized_path:
                candidates.append((app_root / 'data' / normalized_path).resolve())

        resolved_path = None
        for candidate in candidates:
            try:
                candidate.relative_to(app_root)
            except ValueError:
                # Skip paths escaping the project directory
                continue

            if candidate.exists():
                resolved_path = candidate
                break

        if resolved_path is None:
            return jsonify({'valid': False, 'error': 'Path does not exist'})

        # Determine expected type if not explicitly provided
        if not expected_type:
            expected_type = {
                'csv': 'directory',
                'sqlite': 'file',
                'xlsx': 'file'
            }.get(source_type)

        if expected_type not in {None, 'file', 'directory'}:
            return jsonify({'valid': False, 'error': 'Invalid path type'})

        if expected_type == 'directory':
            if not resolved_path.is_dir():
                return jsonify({'valid': False, 'error': 'Path must be a directory'})
            if source_type == 'csv' and not any(resolved_path.glob('*.csv')):
                return jsonify({'valid': False, 'error': 'No CSV files found in directory'})
        elif expected_type == 'file':
            if not resolved_path.is_file():
                return jsonify({'valid': False, 'error': 'Path must be a file'})

        return jsonify({
            'valid': True,
            'normalized_path': str(resolved_path)
        })

    except Exception as e:
        return jsonify({'valid': False, 'error': str(e)})


@app.route('/tree')
def tree_view():
    """Tree view page"""
    return render_template('tree_view.html')


@app.route('/api/tree-data')
def get_tree_data():
    """Get hierarchical tree data for all projects"""
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        projects = db.list_projects()
        tree_data = []
        
        for project in projects:
            # Get metadata for this project
            metadata, no_data = db.get_all_metadata(project['id'])
            
            if not no_data:
                # Convert metadata to tree structure
                tables = []
                for table_name, table_info in metadata.items():
                    table_data = {
                        'id': table_info['id'],
                        'name': table_name,
                        'row_count': table_info['row_count'],
                        'has_phi': table_info['has_phi'],
                        'columns': []
                    }
                    
                    for column in table_info['columns']:
                        # Ensure all values are JSON serializable
                        column_data = {
                            'name': str(column['name']),
                            'type': str(column['type']),
                            'nullable': bool(column['nullable']),
                            'unique_count': int(column['unique_count']) if column['unique_count'] is not None else 0,
                            'description': str(column['description'] or '')
                        }
                        table_data['columns'].append(column_data)
                    
                    tables.append(table_data)
                
                project_data = {
                    'id': project['id'],
                    'name': project['name'],
                    'source_type': project['source_type'],
                    'tables': tables
                }
                tree_data.append(project_data)
        
        return jsonify(tree_data)
    except Exception as e:
        print(f"Error getting tree data: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/column-details/<int:project_id>/<int:table_id>/<column_name>')
def get_column_details_api(project_id, table_id, column_name):
    """Get detailed column information for tree view"""
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500
        
        # Get basic column information
        column_info, value_info = db.get_column_details(table_id, column_name)
        
        # Get current project to determine data source
        project = db.get_project_by_id(project_id)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        project_config = json.loads(project['config'])
        
        # Handle different data sources
        if project['source_type'] == 'csv':
            csv_path = Path(project_config['path']) / f"{column_info['table_name']}.csv"
            df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            import sqlite3
            conn = sqlite3.connect(project_config['database_path'])
            df = pd.read_sql_query(f"SELECT * FROM {column_info['table_name']}", conn)
            conn.close()
        elif project['source_type'] == 'xlsx':
            # For XLSX, read the specific worksheet
            xlsx_path = project_config['file_path']
            df = pd.read_excel(xlsx_path, sheet_name=column_info['table_name'])
        else:
            return jsonify({'error': 'Unsupported data source type'}), 400
        
        # Calculate value frequencies with safe serialization
        value_counts_raw = df[column_name].value_counts().to_dict()
        value_counts = {}
        for k, v in value_counts_raw.items():
            # Convert keys and values to JSON-serializable types
            key = str(k) if k is not None else 'null'
            value = int(v) if hasattr(v, '__int__') else v
            value_counts[key] = value
        
        # Calculate statistics with proper type conversion
        null_count = int(df[column_name].isnull().sum())
        total_rows = len(df)
        null_percentage = (null_count / total_rows) * 100 if total_rows > 0 else 0
        
        # Get sample values safely
        sample_data = df[column_name].dropna().sample(min(5, len(df[column_name].dropna()))).tolist() if len(df[column_name].dropna()) > 0 else []
        sample_values = []
        for x in sample_data:
            try:
                sample_values.append(str(x))
            except:
                sample_values.append('<non-serializable>')
        
        # Get most common value safely
        mode_values = df[column_name].mode()
        most_common = str(mode_values.iloc[0]) if not mode_values.empty else None
        
        stats = {
            'null_count': null_count,
            'null_percentage': float(null_percentage),
            'unique_count': int(df[column_name].nunique()),
            'most_common': most_common,
            'sample_values': sample_values
        }
        
        # Create frequency data with safe serialization
        frequencies = []
        for value, count in value_counts.items():
            try:
                freq_item = {
                    'value': str(value),
                    'count': int(count),
                    'description': next((vi['description'] for vi in value_info if vi['value'] == str(value)), '')
                }
                frequencies.append(freq_item)
            except Exception as e:
                print(f"Error processing frequency item: {value}, {count}, {e}")
                continue
        
        # Sort by count descending
        frequencies.sort(key=lambda x: x['count'], reverse=True)
        
        # Clean column_info to ensure JSON serializability
        clean_column_info = {}
        for key, value in column_info.items():
            try:
                if isinstance(value, bytes):
                    clean_column_info[key] = value.decode('utf-8')
                else:
                    clean_column_info[key] = value
            except:
                clean_column_info[key] = str(value)
        
        return jsonify({
            'column': clean_column_info,
            'stats': stats,
            'frequencies': frequencies
        })
        
    except Exception as e:
        print(f"Error getting column details: {str(e)}")
        return jsonify({'error': str(e)}), 500
@app.route('/api/ollama/prompt', methods=['GET'])
def get_ai_prompt():
    """Get current AI column description prompt"""
    try:
        # Default prompt
        default_prompt = "What would be a good column description for a meta data repository for the following: column name: {column_name}; data type: {data_type}; sample values: Sample values: {sample_values}. Respond with a concise sentence (If you do not know then reply with \"Undetermined\") in JSON format only."
        
        # Try to load from config file
        prompt_config_file = 'ai_prompt_config.json'
        if os.path.exists(prompt_config_file):
            with open(prompt_config_file, 'r') as f:
                config = json.load(f)
                return jsonify({
                    'prompt': config.get('prompt', default_prompt),
                    'last_updated': config.get('last_updated', None)
                })
        
        return jsonify({
            'prompt': default_prompt,
            'last_updated': None
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ollama/prompt', methods=['POST'])
def save_ai_prompt():
    """Save AI column description prompt"""
    try:
        data = request.json
        prompt = data.get('prompt', '').strip()
        
        if not prompt:
            return jsonify({'error': 'Prompt cannot be empty'}), 400
        
        # Save to config file
        prompt_config_file = 'ai_prompt_config.json'
        config = {
            'prompt': prompt,
            'last_updated': datetime.now().isoformat()
        }
        
        with open(prompt_config_file, 'w') as f:
            json.dump(config, f, indent=2)
        
        return jsonify({'status': 'success', 'message': 'Prompt saved successfully'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ollama/hipaa-prompt', methods=['GET'])
def get_hipaa_prompt():
    """Get current AI HIPAA detection prompt"""
    try:
        # Default HIPAA prompt
        default_prompt = "Is this column a possible HIPAA column? column name: {column_name}; data type: {data_type}; sample values: Sample values: {sample_values}. Respond with a \"Yes or No\" in JSON format only."
        
        # Try to load from config file
        prompt_config_file = 'hipaa_prompt_config.json'
        if os.path.exists(prompt_config_file):
            with open(prompt_config_file, 'r') as f:
                config = json.load(f)
                return jsonify({
                    'prompt': config.get('prompt', default_prompt),
                    'last_updated': config.get('last_updated', None)
                })
        
        return jsonify({
            'prompt': default_prompt,
            'last_updated': None
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ollama/hipaa-prompt', methods=['POST'])
def save_hipaa_prompt():
    """Save AI HIPAA detection prompt"""
    try:
        data = request.json
        prompt = data.get('prompt', '').strip()
        
        if not prompt:
            return jsonify({'error': 'HIPAA prompt cannot be empty'}), 400
        
        # Save to config file
        prompt_config_file = 'hipaa_prompt_config.json'
        config = {
            'prompt': prompt,
            'last_updated': datetime.now().isoformat()
        }
        
        with open(prompt_config_file, 'w') as f:
            json.dump(config, f, indent=2)
        
        return jsonify({'status': 'success', 'message': 'HIPAA prompt saved successfully'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def detect_hipaa_with_ai(column_name, data_type, sample_values):
    """Detect if column contains HIPAA data using Ollama AI"""
    try:
        # Load Ollama configuration
        config_file = 'ollama_config.json'
        if not os.path.exists(config_file):
            return False
        
        with open(config_file, 'r') as f:
            config = json.load(f)
        
        ip_address = config.get('ip_address', '127.0.0.1')
        port = config.get('port', 11434)
        model = config.get('selected_model')
        
        if not model:
            return False
        
        # Format sample values for display
        if isinstance(sample_values, list):
            sample_values_str = ', '.join(str(v) for v in sample_values[:10])  # Limit to first 10 values
        else:
            sample_values_str = str(sample_values)
        
        # Load configurable HIPAA prompt template
        default_prompt = "Is this column a possible HIPAA column? column name: {column_name}; data type: {data_type}; sample values: Sample values: {sample_values}. Respond with a \"Yes or No\" in JSON format only."
        
        prompt_template = default_prompt
        prompt_config_file = 'hipaa_prompt_config.json'
        if os.path.exists(prompt_config_file):
            try:
                with open(prompt_config_file, 'r') as f:
                    prompt_config = json.load(f)
                    prompt_template = prompt_config.get('prompt', default_prompt)
            except Exception as e:
                print(f"Error loading HIPAA prompt config: {e}")
        
        # Create the prompt using the template with placeholders
        prompt = prompt_template.format(
            column_name=column_name,
            data_type=data_type,
            sample_values=sample_values_str
        )
        
        # Make request to Ollama
        url = f"http://{ip_address}:{port}/api/generate"
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False
        }
        
        response = requests.post(url, json=payload, timeout=30)
        if response.status_code == 200:
            result = response.json()
            generated_text = result.get('response', '').strip().lower()
            
            # Try to extract JSON from the response
            try:
                import re
                json_match = re.search(r'\{.*\}', generated_text, re.DOTALL)
                if json_match:
                    json_data = json.loads(json_match.group())
                    # Look for common keys that might contain the yes/no response
                    for key in ['answer', 'result', 'response', 'hipaa', 'is_hipaa']:
                        if key in json_data:
                            return 'yes' in str(json_data[key]).lower()
                
                # If no JSON found, look for yes/no in the text
                if 'yes' in generated_text and 'no' not in generated_text:
                    return True
                elif 'no' in generated_text and 'yes' not in generated_text:
                    return False
                    
            except json.JSONDecodeError:
                # If JSON parsing fails, look for yes/no in plain text
                if 'yes' in generated_text and 'no' not in generated_text:
                    return True
                elif 'no' in generated_text and 'yes' not in generated_text:
                    return False
        
        return False  # Default to false if unclear response
        
    except Exception as e:
        print(f"Error in AI HIPAA detection: {str(e)}")
        return False  # Fallback to false on error


def generate_column_description_with_ai(column_name, data_type, sample_values):
    """Generate column description using Ollama AI"""
    try:
        # Load Ollama configuration
        config_file = 'ollama_config.json'
        if not os.path.exists(config_file):
            return None
        
        with open(config_file, 'r') as f:
            config = json.load(f)
        
        ip_address = config.get('ip_address', '127.0.0.1')
        port = config.get('port', 11434)
        model = config.get('selected_model')
        
        if not model:
            return None
        
        # Format sample values for display
        if isinstance(sample_values, list):
            sample_values_str = ', '.join(str(v) for v in sample_values[:10])  # Limit to first 10 values
        else:
            sample_values_str = str(sample_values)
        
        # Load configurable prompt template
        default_prompt = "What would be a good column description for a meta data repository for the following: column name: {column_name}; data type: {data_type}; sample values: Sample values: {sample_values}. Respond with a concise sentence (If you do not know then reply with \"Undetermined\") in JSON format only."
        
        prompt_template = default_prompt
        prompt_config_file = 'ai_prompt_config.json'
        if os.path.exists(prompt_config_file):
            try:
                with open(prompt_config_file, 'r') as f:
                    prompt_config = json.load(f)
                    prompt_template = prompt_config.get('prompt', default_prompt)
            except Exception as e:
                print(f"Error loading prompt config: {e}")
        
        # Create the prompt using the template with placeholders
        prompt = prompt_template.format(
            column_name=column_name,
            data_type=data_type,
            sample_values=sample_values_str
        )
        
        # Make request to Ollama
        url = f"http://{ip_address}:{port}/api/generate"
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False
        }
        
        response = requests.post(url, json=payload, timeout=30)
        if response.status_code == 200:
            result = response.json()
            generated_text = result.get('response', '').strip()
            
            # Try to extract JSON from the response
            try:
                # Look for JSON in the response
                import re
                json_match = re.search(r'\{.*\}', generated_text, re.DOTALL)
                if json_match:
                    json_data = json.loads(json_match.group())
                    # Look for common keys that might contain the description
                    for key in ['description', 'summary', 'definition', 'meaning', 'column_description']:
                        if key in json_data:
                            return json_data[key]
                
                # If no JSON found or no expected keys, try to extract from structured text
                if 'undetermined' in generated_text.lower():
                    return 'Undetermined'
                
                # Look for key-value patterns like "column_description: The category..."
                key_value_match = re.search(r'column_description:\s*(.+?)(?:\n|$)', generated_text, re.IGNORECASE)
                if key_value_match:
                    return key_value_match.group(1).strip()
                
                # Remove markdown formatting and common artifacts
                clean_text = generated_text.replace('```json', '').replace('```', '').replace('{', '').replace('}', '').replace('"', '').strip()
                
                # Try to extract the first meaningful sentence
                lines = clean_text.split('\n')
                for line in lines:
                    line = line.strip()
                    if line and len(line) > 10 and not line.startswith('column'):
                        return line
                
                if clean_text and len(clean_text) > 5:  # Basic validation
                    return clean_text
                    
            except json.JSONDecodeError:
                # If JSON parsing fails, try to extract meaningful text
                if 'undetermined' in generated_text.lower():
                    return 'Undetermined'
                
                # Return the first sentence or up to 200 characters
                sentences = generated_text.split('.')
                if sentences and len(sentences[0].strip()) > 5:
                    return sentences[0].strip()
                elif len(generated_text) <= 200:
                    return generated_text
        
        return None
        
    except Exception as e:
        print(f"Error generating AI description: {str(e)}")
        return None


@app.route('/api/projects/<int:project_id>/ai-config', methods=['GET'])
def get_project_ai_config(project_id):
    """Get AI configuration for a specific project"""
    try:
        project = db.get_project_by_id(project_id)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        # Parse config JSON to get AI settings
        config = json.loads(project['config'])
        ai_config = {
            'use_ai_descriptions': config.get('use_ai_descriptions', False),
            'use_ai_hipaa': config.get('use_ai_hipaa', False)
        }
        
        return jsonify(ai_config)
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/projects/<int:project_id>/ai-config', methods=['POST'])
def save_project_ai_config(project_id):
    """Save AI configuration for a specific project"""
    try:
        project = db.get_project_by_id(project_id)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        data = request.get_json()
        use_ai_descriptions = data.get('use_ai_descriptions', False)
        use_ai_hipaa = data.get('use_ai_hipaa', False)
        
        # Parse existing config and update AI settings
        config = json.loads(project['config'])
        config['use_ai_descriptions'] = use_ai_descriptions
        config['use_ai_hipaa'] = use_ai_hipaa
        
        # Update project config in database
        conn = db.get_connection()
        try:
            c = conn.cursor()
            c.execute('UPDATE projects SET config = ? WHERE id = ?', (json.dumps(config), project_id))
            conn.commit()
            
            return jsonify({'success': True, 'message': 'AI configuration saved successfully'})
            
        except Exception as e:
            conn.rollback()
            raise
        finally:
            conn.close()
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/celery/active-tasks')
def get_active_celery_tasks():
    """Get active Celery tasks with progress information"""
    try:
        from celery_app import celery
        from datetime import datetime
        import time
        
        # Get active tasks from Celery
        inspect = celery.control.inspect()
        active_tasks_raw = inspect.active()
        
        tasks = []
        statistics = {
            'total': 0,
            'successful': 0,
            'pending': 0,
            'failed': 0
        }
        
        if active_tasks_raw:
            for worker, worker_tasks in active_tasks_raw.items():
                for task_info in worker_tasks:
                    task_id = task_info.get('id')
                    if task_id:
                        # Get task details from Celery result backend
                        task = celery.AsyncResult(task_id)
                        
                        # Calculate duration
                        started_time = task_info.get('time_start')
                        duration = 0
                        started_str = 'Unknown'
                        
                        if started_time:
                            try:
                                duration = time.time() - started_time
                                started_dt = datetime.fromtimestamp(started_time)
                                started_str = started_dt.strftime('%H:%M:%S')
                            except (ValueError, TypeError):
                                pass
                        
                        # Get task progress info
                        progress_info = None
                        status_text = 'Processing...'
                        
                        if task.state == 'PROGRESS' and task.info:
                            progress_info = {
                                'current': task.info.get('current', 0),
                                'total': task.info.get('total', 100)
                            }
                            status_text = task.info.get('status', 'Processing...')
                            
                            # Add table/column info if available
                            if task.info.get('current_table'):
                                status_text += f" - Table: {task.info.get('current_table')}"
                            if task.info.get('current_column'):
                                status_text += f" - Column: {task.info.get('current_column')}"
                        
                        task_data = {
                            'id': task_id,
                            'name': task_info.get('name', '').replace('celery_tasks.', ''),
                            'status': status_text,
                            'started': started_str,
                            'duration': duration,
                            'progress': progress_info,
                            'worker': worker
                        }
                        
                        tasks.append(task_data)
                        statistics['total'] += 1
                        
                        # Count by status
                        if task.state == 'PROGRESS':
                            statistics['pending'] += 1
                        elif task.state == 'SUCCESS':
                            statistics['successful'] += 1
                        elif task.state == 'FAILURE':
                            statistics['failed'] += 1
        
        # Get completed task statistics (simplified)
        # Note: This is a basic implementation. In production, you'd want to query
        # a proper task history database or Celery's result backend more comprehensively
        
        return jsonify({
            'tasks': tasks,
            'statistics': statistics,
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        print(f"Error getting Celery tasks: {str(e)}")
        return jsonify({
            'tasks': [],
            'statistics': {'total': 0, 'successful': 0, 'pending': 0, 'failed': 0},
            'error': str(e)
        }), 500


@app.route('/api/celery/task-history')
def get_celery_task_history():
    """Get completed Celery task history with AI processing statistics"""
    try:
        from celery_app import celery
        from datetime import datetime, timedelta
        import time
        
        # Get Redis connection to query task history
        # Note: This is a simplified implementation. In production, you'd want
        # to store task history in a dedicated database table
        
        tasks = []
        
        # Try to get some task results from Redis
        # This is a basic implementation - you might want to enhance this
        try:
            # Get recent task IDs from Redis (simplified approach)
            import redis
            r = redis.Redis(host='localhost', port=6379, db=0)
            
            # Look for recent task results (this is a simple implementation)
            # In production, you'd store task history in a proper database
            recent_keys = r.keys('celery-task-meta-*')
            
            for key in recent_keys[-20:]:  # Get last 20 tasks
                try:
                    task_data = r.get(key)
                    if task_data:
                        import json
                        task_info = json.loads(task_data)
                        task_id = key.decode('utf-8').replace('celery-task-meta-', '')
                        
                        # Calculate AI statistics from task result
                        ai_stats = None
                        if task_info.get('result') and isinstance(task_info['result'], dict):
                            result = task_info['result']
                            if 'tables_processed' in result:
                                ai_stats = {
                                    'descriptions_generated': result.get('descriptions_generated', 0),
                                    'avg_description_time': result.get('avg_description_time', 'N/A'),
                                    'phi_detected': result.get('phi_detected', 0),
                                    'tables_processed': result.get('tables_processed', 0)
                                }
                        
                        # Format timestamps
                        start_time = 'Unknown'
                        end_time = 'Unknown'
                        duration = 'Unknown'
                        
                        if task_info.get('date_done'):
                            try:
                                end_dt = datetime.fromisoformat(task_info['date_done'].replace('Z', '+00:00'))
                                end_time = end_dt.strftime('%m/%d %H:%M:%S')
                            except:
                                pass
                        
                        task_entry = {
                            'id': task_id[:8] + '...',
                            'name': 'scan_project_with_ai',
                            'status': task_info.get('status', 'UNKNOWN'),
                            'start_time': start_time,
                            'end_time': end_time,
                            'duration': duration,
                            'ai_stats': ai_stats
                        }
                        
                        tasks.append(task_entry)
                        
                except Exception as e:
                    continue
                    
        except ImportError:
            # Redis not available, provide mock data
            tasks = [
                {
                    'id': 'mock-001',
                    'name': 'scan_project_with_ai',
                    'status': 'SUCCESS',
                    'start_time': '12/07 14:30:15',
                    'end_time': '12/07 15:45:22',
                    'duration': '1h 15m 7s',
                    'ai_stats': {
                        'descriptions_generated': 548,
                        'avg_description_time': '2.3',
                        'phi_detected': 12,
                        'tables_processed': 17
                    }
                }
            ]
        except Exception as e:
            # Fallback to empty list
            pass
            
        # Sort by most recent first
        tasks.reverse()
        
        return jsonify({
            'tasks': tasks,
            'total': len(tasks),
            'timestamp': datetime.now().isoformat()
        })
        
    except Exception as e:
        print(f"Error getting Celery task history: {str(e)}")
        return jsonify({
            'tasks': [],
            'total': 0,
            'error': str(e)
        }), 500


# Email Management API Endpoints

@app.route('/api/email/config', methods=['GET'])
def get_email_config():
    """Get email configuration"""
    try:
        config = db.get_email_configuration()
        if config:
            # Don't send password to frontend for security
            config_safe = config.copy()
            config_safe['smtp_password'] = '***' if config['smtp_password'] else ''
            return jsonify(config_safe)
        return jsonify({}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/config', methods=['POST'])
def save_email_config():
    """Save email configuration"""
    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['smtp_server', 'smtp_port', 'smtp_username', 'smtp_password', 'from_email']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        # Validate port is numeric
        try:
            data['smtp_port'] = int(data['smtp_port'])
        except (ValueError, TypeError):
            return jsonify({'error': 'smtp_port must be a number'}), 400
        
        # Save configuration
        success = db.save_email_configuration(data)
        if success:
            return jsonify({'success': True, 'message': 'Email configuration saved successfully'})
        else:
            return jsonify({'error': 'Failed to save email configuration'}), 500
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/test', methods=['POST'])
def test_email_connection():
    """Test email SMTP connection"""
    try:
        data = request.get_json()
        
        # Test SMTP connection
        smtp_server = data.get('smtp_server')
        smtp_port = int(data.get('smtp_port', 587))
        smtp_username = data.get('smtp_username')
        smtp_password = data.get('smtp_password')
        use_tls = data.get('use_tls', True)
        
        if use_tls:
            server = smtplib.SMTP(smtp_server, smtp_port)
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(smtp_server, smtp_port)
        
        server.login(smtp_username, smtp_password)
        server.quit()
        
        return jsonify({'success': True, 'message': 'SMTP connection successful'})
        
    except smtplib.SMTPAuthenticationError:
        return jsonify({'error': 'SMTP authentication failed. Check username and password.'}), 400
    except smtplib.SMTPConnectError:
        return jsonify({'error': 'Failed to connect to SMTP server. Check server and port.'}), 400
    except Exception as e:
        return jsonify({'error': f'SMTP connection failed: {str(e)}'}), 400


@app.route('/api/email/authorized', methods=['GET'])
def get_authorized_emails():
    """Get all authorized email addresses"""
    try:
        emails = db.get_authorized_emails()
        return jsonify(emails)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/authorized', methods=['POST'])
def add_authorized_email():
    """Add a new authorized email address"""
    try:
        data = request.get_json()
        name = data.get('name', '').strip()
        email = data.get('email', '').strip()
        
        if not name or not email:
            return jsonify({'error': 'Name and email are required'}), 400
        
        # Basic email validation
        if '@' not in email or '.' not in email:
            return jsonify({'error': 'Invalid email format'}), 400
        
        email_id = db.add_authorized_email(name, email)
        if email_id:
            return jsonify({'success': True, 'message': 'Email added successfully', 'id': email_id})
        else:
            return jsonify({'error': 'Failed to add email'}), 500
            
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/authorized/<int:email_id>', methods=['PUT'])
def update_authorized_email(email_id):
    """Update an authorized email address"""
    try:
        data = request.get_json()
        name = data.get('name', '').strip()
        email = data.get('email', '').strip()
        
        if not name or not email:
            return jsonify({'error': 'Name and email are required'}), 400
        
        # Basic email validation
        if '@' not in email or '.' not in email:
            return jsonify({'error': 'Invalid email format'}), 400
        
        success = db.update_authorized_email(email_id, name, email)
        if success:
            return jsonify({'success': True, 'message': 'Email updated successfully'})
        else:
            return jsonify({'error': 'Email not found or failed to update'}), 404
            
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/authorized/<int:email_id>', methods=['DELETE'])
def delete_authorized_email(email_id):
    """Delete an authorized email address"""
    try:
        success = db.delete_authorized_email(email_id)
        if success:
            return jsonify({'success': True, 'message': 'Email deleted successfully'})
        else:
            return jsonify({'error': 'Email not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/log', methods=['GET'])
def get_email_log():
    """Get email log entries"""
    try:
        limit = request.args.get('limit', 100, type=int)
        logs = db.get_email_log(limit)
        return jsonify(logs)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def send_email(recipient_email, subject, body, email_type='manual'):
    """Send an email to an authorized recipient"""
    try:
        # Check if email is authorized
        if not db.is_email_authorized(recipient_email):
            raise ValueError(f"Email {recipient_email} is not authorized to receive emails")
        
        # Get email configuration
        config = db.get_email_configuration()
        if not config:
            raise ValueError("Email configuration not found. Please configure SMTP settings first.")
        
        # Get recipient info
        authorized_emails = db.get_authorized_emails()
        recipient_info = next((e for e in authorized_emails if e['email'] == recipient_email), None)
        recipient_name = recipient_info['name'] if recipient_info else 'Unknown'
        
        # Create message
        msg = MIMEMultipart()
        msg['From'] = f"{config.get('from_name', 'Metadata Repository')} <{config['from_email']}>"
        msg['To'] = recipient_email
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body, 'html'))
        
        # Connect to SMTP server and send
        if config['use_tls']:
            server = smtplib.SMTP(config['smtp_server'], config['smtp_port'])
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(config['smtp_server'], config['smtp_port'])
        
        server.login(config['smtp_username'], config['smtp_password'])
        text = msg.as_string()
        server.sendmail(config['from_email'], recipient_email, text)
        server.quit()
        
        # Log successful send
        db.log_email(recipient_email, recipient_name, subject, body, 'sent', None, email_type)
        
        return True
        
    except Exception as e:
        # Log failed send
        recipient_name = 'Unknown'
        try:
            authorized_emails = db.get_authorized_emails()
            recipient_info = next((e for e in authorized_emails if e['email'] == recipient_email), None)
            recipient_name = recipient_info['name'] if recipient_info else 'Unknown'
        except:
            pass
        
        db.log_email(recipient_email, recipient_name, subject, body, 'failed', str(e), email_type)
        raise


@app.route('/api/email/send', methods=['POST'])
def send_email_endpoint():
    """Send an email (API endpoint for testing)"""
    try:
        data = request.get_json()
        recipient_email = data.get('recipient_email')
        subject = data.get('subject')
        body = data.get('body')
        
        if not recipient_email or not subject or not body:
            return jsonify({'error': 'recipient_email, subject, and body are required'}), 400
        
        send_email(recipient_email, subject, body, 'api')
        return jsonify({'success': True, 'message': 'Email sent successfully'})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# PDF Generation API Endpoints

def create_value_frequency_chart(frequencies, column_name, chart_type='pie'):
    """Create a chart for value frequencies"""
    if not frequencies:
        return None
    
    try:
        # Limit to top 10 values for readability
        top_frequencies = frequencies[:10] if len(frequencies) > 10 else frequencies
        
        if chart_type == 'pie' and len(top_frequencies) <= 8:
            # Create pie chart for categorical data with few values
            drawing = Drawing(400, 200)
            pie = Pie()
            pie.x = 50
            pie.y = 50
            pie.width = 150
            pie.height = 150
            
            # Prepare data
            values = [freq['count'] for freq in top_frequencies]
            labels = [freq['value'][:15] + ('...' if len(freq['value']) > 15 else '') 
                     for freq in top_frequencies]
            
            pie.data = values
            pie.labels = labels
            pie.slices.strokeWidth = 0.5
            
            # Add colors
            colors_list = [colors.red, colors.blue, colors.green, colors.yellow, 
                          colors.orange, colors.purple, colors.cyan, colors.pink]
            for i, slice in enumerate(pie.slices):
                slice.fillColor = colors_list[i % len(colors_list)]
            
            drawing.add(pie)
            return drawing
        else:
            # Create bar chart for data with many values or continuous data
            drawing = Drawing(400, 250)
            bar_chart = VerticalBarChart()
            bar_chart.x = 50
            bar_chart.y = 50
            bar_chart.width = 300
            bar_chart.height = 150
            
            # Prepare data
            values = [freq['count'] for freq in top_frequencies]
            labels = [freq['value'][:10] + ('...' if len(freq['value']) > 10 else '') 
                     for freq in top_frequencies]
            
            bar_chart.data = [values]
            bar_chart.categoryAxis.categoryNames = labels
            bar_chart.bars[0].fillColor = colors.darkblue
            
            drawing.add(bar_chart)
            return drawing
            
    except Exception as e:
        print(f"Error creating chart for {column_name}: {str(e)}")
        return None


def get_detailed_column_info(project, table_id, table_name, column_name):
    """Get detailed column information including statistics and frequencies"""
    try:
        project_config = json.loads(project['config'])
        
        # Get column details from database
        column_info, value_info = db.get_column_details(table_id, column_name)
        
        # Get actual data for statistics and value frequencies
        df = None
        if project['source_type'] == 'csv':
            csv_path = Path(project_config['path']) / f"{table_name}.csv"
            if csv_path.exists():
                df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            import sqlite3
            conn = sqlite3.connect(project_config['database_path'])
            df = pd.read_sql_query(f"SELECT * FROM `{table_name}`", conn)
            conn.close()
        elif project['source_type'] == 'xlsx':
            xlsx_path = project_config['file_path']
            df = pd.read_excel(xlsx_path, sheet_name=table_name)
        
        # Calculate statistics if we have data
        stats = {}
        fresh_value_info = []
        
        if df is not None and column_name in df.columns:
            column_data = df[column_name]
            total_rows = len(df)
            null_count = column_data.isnull().sum()
            null_percentage = (null_count / total_rows) * 100 if total_rows > 0 else 0
            
            stats = {
                'null_count': int(null_count),
                'null_percentage': float(null_percentage),
                'unique_count': int(column_data.nunique()),
                'total_rows': total_rows
            }
            
            # Add type-specific statistics
            if column_data.dtype in ['int64', 'float64']:
                stats['min_value'] = column_data.min()
                stats['max_value'] = column_data.max()
                stats['mean_value'] = column_data.mean()
                stats['median_value'] = column_data.median()
            
            # Generate fresh value frequencies from actual data
            # Limit to top 50 values to avoid performance issues
            value_counts = column_data.value_counts().head(50).to_dict()
            
            for value, frequency in value_counts.items():
                # Look for existing description in database
                existing_desc = ''
                for vi in value_info:
                    if str(vi.get('value', '')) == str(value):
                        existing_desc = vi.get('description', '')
                        break
                
                fresh_value_info.append({
                    'value': value,
                    'frequency': int(frequency),
                    'description': existing_desc
                })
            
            # Sort by frequency (descending)
            fresh_value_info.sort(key=lambda x: x['frequency'], reverse=True)
        
        # Use fresh value info if we generated it, otherwise fall back to database
        final_value_info = fresh_value_info if fresh_value_info else value_info
        
        return stats, final_value_info
        
    except Exception as e:
        print(f"Error getting detailed column info for {column_name}: {str(e)}")
        return {}, []


def generate_pdf_report(project_name, selected_tables, metadata, project=None):
    """Generate a comprehensive PDF report"""
    try:
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
        filename = f"{project_name}_report_{uuid.uuid4().hex[:8]}.pdf"
        
        # Create PDF document
        doc = SimpleDocTemplate(temp_file.name, pagesize=A4,
                              rightMargin=72, leftMargin=72,
                              topMargin=72, bottomMargin=18)
        
        # Container for the 'Flowable' objects
        story = []
        
        # Get styles
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            spaceAfter=30,
            alignment=TA_CENTER,
            textColor=colors.darkblue
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=16,
            spaceAfter=12,
            textColor=colors.darkblue
        )
        
        # Title Page
        story.append(Paragraph(f"{project_name} - Metadata Report", title_style))
        story.append(Spacer(1, 0.5*inch))
        
        # Generate current date
        from datetime import datetime
        story.append(Paragraph(f"Generated on: {datetime.now().strftime('%B %d, %Y at %I:%M %p')}", styles['Normal']))
        story.append(Spacer(1, 0.2*inch))
        
        # Database Overview Section
        story.append(Paragraph("Database Overview", heading_style))
        story.append(Spacer(1, 0.1*inch))
        
        # Create overview table data with proper text wrapping
        overview_header_style = ParagraphStyle(
            'OverviewHeader',
            parent=styles['Normal'],
            fontSize=12,
            textColor=colors.whitesmoke,
            alignment=TA_CENTER
        )
        
        overview_text_style = ParagraphStyle(
            'OverviewText',
            parent=styles['Normal'],
            fontSize=10,
            leading=12,
            alignment=TA_CENTER
        )
        
        overview_data = [[
            Paragraph('<b>Table Name</b>', overview_header_style),
            Paragraph('<b>Number of Columns</b>', overview_header_style),
            Paragraph('<b>Row Count</b>', overview_header_style),
            Paragraph('<b>Contains PHI</b>', overview_header_style)
        ]]
        
        total_tables = 0
        total_columns = 0
        phi_tables = 0
        
        for table_name in selected_tables:
            if table_name in metadata:
                table_info = metadata[table_name]
                num_columns = len(table_info['columns'])
                row_count = table_info.get('row_count', 'Unknown')
                has_phi = 'Yes' if table_info.get('has_phi', False) else 'No'
                
                overview_data.append([
                    Paragraph(table_name, overview_text_style),
                    Paragraph(str(num_columns), overview_text_style),
                    Paragraph(str(row_count), overview_text_style),
                    Paragraph(has_phi, overview_text_style)
                ])
                
                total_tables += 1
                total_columns += num_columns
                if table_info.get('has_phi', False):
                    phi_tables += 1
        
        # Add summary row
        summary_style = ParagraphStyle(
            'SummaryText',
            parent=styles['Normal'],
            fontSize=10,
            leading=12,
            alignment=TA_CENTER,
            textColor=colors.black
        )
        
        overview_data.append([
            Paragraph('<b>TOTAL</b>', summary_style),
            Paragraph(f'<b>{total_columns} columns</b>', summary_style),
            Paragraph(f'<b>{total_tables} tables</b>', summary_style),
            Paragraph(f'<b>{phi_tables} with PHI</b>', summary_style)
        ])
        
        # Create and style overview table
        overview_table = Table(overview_data, colWidths=[2.5*inch, 1.5*inch, 1.5*inch, 1*inch])
        overview_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.darkblue),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('TOPPADDING', (0, 1), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('BACKGROUND', (0, 1), (-1, -2), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('ROWBACKGROUNDS', (0, 1), (-1, -2), [colors.beige, colors.white])
        ]))
        
        story.append(overview_table)
        story.append(PageBreak())
        
        # Individual Table Details
        for table_name in selected_tables:
            if table_name in metadata:
                table_info = metadata[table_name]
                
                # Table Header
                story.append(Paragraph(f"Table: {table_name}", heading_style))
                story.append(Spacer(1, 0.1*inch))
                
                # Table description if available
                description = table_info.get('description', '')
                if description and description.strip():
                    story.append(Paragraph(f"Description: {description}", styles['Normal']))
                    story.append(Spacer(1, 0.1*inch))
                
                # Table statistics
                stats_data = []
                stats_data.append(['Number of Columns', str(len(table_info['columns']))])
                if table_info.get('row_count'):
                    stats_data.append(['Row Count', str(table_info['row_count'])])
                if 'has_phi' in table_info:
                    stats_data.append(['Contains PHI', 'Yes' if table_info['has_phi'] else 'No'])
                
                if stats_data:
                    stats_table = Table(stats_data, colWidths=[2*inch, 2*inch])
                    stats_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP')
                    ]))
                    story.append(stats_table)
                    story.append(Spacer(1, 0.2*inch))
                
                # Column Details with Statistics and Charts
                story.append(Paragraph("Detailed Column Analysis:", styles['Heading3']))
                story.append(Spacer(1, 0.2*inch))
                
                for column in table_info['columns']:
                    column_name = column.get('name', 'Unknown')
                    data_type = column.get('type', 'Unknown')
                    description = column.get('description', '') or 'No description'
                    has_phi = 'Yes' if column.get('has_phi', False) else 'No'
                    
                    # Column Header
                    column_header_style = ParagraphStyle(
                        'ColumnHeader',
                        parent=styles['Heading4'],
                        fontSize=12,
                        textColor=colors.darkblue,
                        spaceAfter=6
                    )
                    story.append(Paragraph(f"Column: {column_name}", column_header_style))
                    
                    # Basic Information Table with proper text wrapping
                    description_paragraph = Paragraph(description, styles['Normal'])
                    data_type_paragraph = Paragraph(data_type, styles['Normal'])
                    
                    basic_info_data = [
                        [Paragraph('<b>Data Type</b>', styles['Normal']), data_type_paragraph],
                        [Paragraph('<b>Description</b>', styles['Normal']), description_paragraph],
                        [Paragraph('<b>Contains PHI</b>', styles['Normal']), Paragraph(has_phi, styles['Normal'])]
                    ]
                    
                    basic_info_table = Table(basic_info_data, colWidths=[1.5*inch, 4.5*inch])
                    basic_info_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
                        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('FONTSIZE', (0, 0), (-1, -1), 9),
                        ('TOPPADDING', (0, 0), (-1, -1), 4),
                        ('BOTTOMPADDING', (0, 0), (-1, -1), 4)
                    ]))
                    story.append(basic_info_table)
                    story.append(Spacer(1, 0.1*inch))
                    
                    # Get detailed statistics and value frequencies if project info available
                    if project:
                        try:
                            stats, value_frequencies = get_detailed_column_info(
                                project, table_info['id'], table_name, column_name
                            )
                            
                            # Add statistics if available
                            if stats:
                                story.append(Paragraph("Statistics:", styles['Heading5']))
                                
                                stats_data = []
                                if 'total_rows' in stats:
                                    stats_data.append(['Total Rows', str(stats['total_rows'])])
                                if 'null_count' in stats:
                                    stats_data.append(['Null Values', f"{stats['null_count']} ({stats.get('null_percentage', 0):.1f}%)"])
                                if 'unique_count' in stats:
                                    stats_data.append(['Unique Values', str(stats['unique_count'])])
                                if 'min_value' in stats:
                                    stats_data.append(['Min Value', str(stats['min_value'])])
                                if 'max_value' in stats:
                                    stats_data.append(['Max Value', str(stats['max_value'])])
                                if 'mean_value' in stats:
                                    stats_data.append(['Mean', f"{stats['mean_value']:.2f}"])
                                if 'median_value' in stats:
                                    stats_data.append(['Median', f"{stats['median_value']:.2f}"])
                                
                                if stats_data:
                                    stats_table = Table(stats_data, colWidths=[1.5*inch, 2*inch])
                                    stats_table.setStyle(TableStyle([
                                        ('BACKGROUND', (0, 0), (0, -1), colors.lightblue),
                                        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                                        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                                        ('FONTSIZE', (0, 0), (-1, -1), 9),
                                        ('TOPPADDING', (0, 0), (-1, -1), 4),
                                        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                                        ('LEFTPADDING', (0, 0), (-1, -1), 6),
                                        ('RIGHTPADDING', (0, 0), (-1, -1), 6)
                                    ]))
                                    story.append(stats_table)
                                    story.append(Spacer(1, 0.1*inch))
                            
                            # Add value frequencies and chart if available
                            if value_frequencies and len(value_frequencies) > 0:
                                story.append(Paragraph("Value Frequencies:", styles['Heading5']))
                                
                                # Create chart
                                chart = create_value_frequency_chart(value_frequencies, column_name)
                                if chart:
                                    story.append(chart)
                                    story.append(Spacer(1, 0.1*inch))
                                
                                # Add frequency table (top 20 values)
                                freq_data = [['Value', 'Count', 'Percentage', 'Description']]
                                total_count = sum(f['frequency'] for f in value_frequencies if f.get('frequency'))
                                
                                for freq in value_frequencies[:20]:  # Limit to top 20
                                    value = str(freq.get('value', 'Unknown'))[:25]  # Limit value length
                                    count = freq.get('frequency', 0)
                                    percentage = (count / total_count * 100) if total_count > 0 else 0
                                    description = str(freq.get('description', ''))[:30]  # Limit description length
                                    freq_data.append([value, str(count), f"{percentage:.1f}%", description])
                                
                                freq_table = Table(freq_data, colWidths=[1.8*inch, 0.8*inch, 0.8*inch, 1.1*inch])
                                freq_table.setStyle(TableStyle([
                                    ('BACKGROUND', (0, 0), (-1, 0), colors.darkgreen),
                                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                                    ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                                    ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
                                    ('GRID', (0, 0), (-1, -1), 1, colors.black),
                                    ('FONTSIZE', (0, 0), (-1, -1), 8),
                                    ('TOPPADDING', (0, 0), (-1, -1), 3),
                                    ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.lightgreen, colors.white])
                                ]))
                                story.append(freq_table)
                            
                        except Exception as e:
                            print(f"Error getting detailed info for column {column_name}: {str(e)}")
                    
                    story.append(Spacer(1, 0.2*inch))
                
                # Add page break between tables (except for the last one)
                if table_name != selected_tables[-1]:
                    story.append(PageBreak())
        
        # Build PDF
        doc.build(story)
        temp_file.close()
        
        return temp_file.name, filename
        
    except Exception as e:
        print(f"Error generating PDF: {str(e)}")
        if 'temp_file' in locals():
            temp_file.close()
            if os.path.exists(temp_file.name):
                os.unlink(temp_file.name)
        raise


@app.route('/api/generate-pdf', methods=['POST'])
def generate_pdf():
    """Generate PDF report for selected tables"""
    try:
        data = request.get_json()
        selected_tables = data.get('tables', [])
        project_name = data.get('project_name', 'Database')
        
        if not selected_tables:
            return jsonify({'error': 'No tables selected'}), 400
        
        # Get current project and metadata
        current_project_name = session.get('current_project')
        if not current_project_name:
            return jsonify({'error': 'No project selected'}), 400
        
        project = db.get_project_by_name(current_project_name)
        if not project:
            return jsonify({'error': 'Project not found'}), 404
        
        # Get metadata for the project
        metadata, no_data = db.get_all_metadata(project['id'])
        if no_data or not metadata:
            return jsonify({'error': 'No metadata found for this project'}), 404
        
        # Generate PDF
        pdf_path, filename = generate_pdf_report(project_name, selected_tables, metadata, project)
        
        # Store PDF path in session for download
        session[f'pdf_{filename}'] = pdf_path
        
        return jsonify({
            'success': True,
            'message': 'PDF generated successfully',
            'filename': filename
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/email/send-with-pdf', methods=['POST'])
def send_email_with_pdf():
    """Send an email with optional PDF attachment"""
    try:
        data = request.get_json()
        recipient_email = data.get('recipient_email')
        subject = data.get('subject')
        body = data.get('body')
        attach_pdf = data.get('attach_pdf', False)
        selected_tables = data.get('selected_tables', [])
        project_name = data.get('project_name', 'Database')
        
        if not recipient_email or not subject or not body:
            return jsonify({'error': 'recipient_email, subject, and body are required'}), 400
        
        # Check if email is authorized
        if not db.is_email_authorized(recipient_email):
            return jsonify({'error': f'Email {recipient_email} is not authorized to receive emails'}), 400
        
        # Get email configuration
        config = db.get_email_configuration()
        if not config:
            return jsonify({'error': 'Email configuration not found. Please configure SMTP settings first.'}), 400
        
        # Get recipient info
        authorized_emails = db.get_authorized_emails()
        recipient_info = next((e for e in authorized_emails if e['email'] == recipient_email), None)
        recipient_name = recipient_info['name'] if recipient_info else 'Unknown'
        
        # Generate PDF if requested
        pdf_path = None
        pdf_filename = None
        
        if attach_pdf and selected_tables:
            # Get current project and metadata
            current_project_name = session.get('current_project')
            if not current_project_name:
                return jsonify({'error': 'No project selected'}), 400
            
            project = db.get_project_by_name(current_project_name)
            if not project:
                return jsonify({'error': 'Project not found'}), 404
            
            # Get metadata for the project
            metadata, no_data = db.get_all_metadata(project['id'])
            if no_data or not metadata:
                return jsonify({'error': 'No metadata found for this project'}), 404
            
            # Generate PDF
            pdf_path, pdf_filename = generate_pdf_report(project_name, selected_tables, metadata, project)
        
        # Create message
        msg = MIMEMultipart()
        msg['From'] = f"{config.get('from_name', 'Metadata Repository')} <{config['from_email']}>"
        msg['To'] = recipient_email
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body, 'html'))
        
        # Attach PDF if generated
        if pdf_path and os.path.exists(pdf_path):
            try:
                with open(pdf_path, 'rb') as attachment:
                    part = MIMEBase('application', 'octet-stream')
                    part.set_payload(attachment.read())
                
                encoders.encode_base64(part)
                part.add_header(
                    'Content-Disposition',
                    f'attachment; filename= {pdf_filename}',
                )
                msg.attach(part)
            except Exception as e:
                print(f"Error attaching PDF: {str(e)}")
                # Continue without attachment rather than failing completely
        
        # Connect to SMTP server and send
        try:
            if config['use_tls']:
                server = smtplib.SMTP(config['smtp_server'], config['smtp_port'])
                server.starttls()
            else:
                server = smtplib.SMTP_SSL(config['smtp_server'], config['smtp_port'])
            
            server.login(config['smtp_username'], config['smtp_password'])
            text = msg.as_string()
            server.sendmail(config['from_email'], recipient_email, text)
            server.quit()
            
            # Log successful send
            email_type = 'pdf_attachment' if attach_pdf else 'manual'
            db.log_email(recipient_email, recipient_name, subject, body, 'sent', None, email_type)
            
            return jsonify({'success': True, 'message': 'Email sent successfully'})
            
        except Exception as e:
            # Log failed send
            email_type = 'pdf_attachment' if attach_pdf else 'manual'
            db.log_email(recipient_email, recipient_name, subject, body, 'failed', str(e), email_type)
            raise
        
        finally:
            # Clean up PDF file
            if pdf_path and os.path.exists(pdf_path):
                try:
                    os.unlink(pdf_path)
                except:
                    pass
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/download-pdf/<filename>')
def download_pdf(filename):
    """Download generated PDF"""
    try:
        pdf_path = session.get(f'pdf_{filename}')
        if not pdf_path or not os.path.exists(pdf_path):
            return jsonify({'error': 'PDF file not found'}), 404
        
        # Send file and clean up
        def remove_file(response):
            try:
                os.unlink(pdf_path)
                session.pop(f'pdf_{filename}', None)
            except:
                pass
            return response
        
        return send_file(pdf_path, as_attachment=True, download_name=filename, 
                        mimetype='application/pdf'), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.errorhandler(404)
def not_found_error(error):
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_error(error):
    return render_template('500.html'), 500


if __name__ == '__main__':
    # Initialize database if it doesn't exist
    if not db.ensure_database():
        print("Failed to initialize database")
        exit(1)

    app.run(host='0.0.0.0', debug=True)