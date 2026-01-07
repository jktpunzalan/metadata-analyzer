# app_local.py - Simplified version for local XAMPP deployment without Celery/Redis
from flask import Flask, render_template, request, jsonify, session, send_file
from pathlib import Path
import database as db
from database import safe_eval
import scanner_local
from erd import generate_mermaid_erd
import pandas as pd
import sqlite3
import os
import json
import requests
from datetime import datetime
from projects import project_manager
import tempfile
import uuid
from config import config

app = Flask(__name__)
app.config.from_object(config['development'])
app.secret_key = app.config['SECRET_KEY']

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
        
        # Get statistics for all projects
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
            
            # Get column and row counts
            for table_name, table_data in metadata.items():
                total_columns += len(table_data.get('columns', []))
                total_rows += table_data.get('row_count', 0)
            
            projects_with_tables.append(project)
        
        # Get metadata for current project (dict keyed by table names)
        current_metadata_dict, _ = db.get_all_metadata(current_project['id'])
        current_metadata = list(current_metadata_dict.values())
        
        # Convert dict metadata list to include table_name for template convenience
        metadata_with_names = []
        for table_name, table_data in current_metadata_dict.items():
            table_entry = dict(table_data)
            table_entry['table_name'] = table_name
            metadata_with_names.append(table_entry)
        
        return render_template('index.html',
                             tables=current_metadata,
                             metadata=metadata_with_names,
                             projects=projects_with_tables,
                             current_project=current_project,
                             total_tables=total_tables,
                             total_columns=total_columns,
                             total_rows=total_rows,
                             project_info=current_project)
    except Exception as e:
        print(f"Error in home route: {e}")
        return f"Error: {str(e)}", 500


@app.route('/table-view')
def table_view():
    """Table view page - same as home but with different active nav"""
    return home()


@app.route('/admin')
def admin():
    """Admin interface for managing projects and scans"""
    try:
        projects, current_project = get_project_context()

        # Collect metadata for current project
        metadata, no_data = db.get_all_metadata(current_project['id'])

        # Enrich projects with table counts
        for project in projects:
            project_metadata, _ = db.get_all_metadata(project['id'])
            project['table_count'] = len(project_metadata)

        return render_template(
            'admin.html',
            projects=projects,
            current_project=current_project,
            metadata=metadata,
            no_data=no_data
        )
    except Exception as exc:
        print(f"Error in admin route: {exc}")
        return f"Error: {exc}", 500


@app.route('/scan', methods=['POST'])
def scan_data():
    """Trigger synchronous data scanning for current project"""
    try:
        project_id = request.json.get('project_id')
        if not project_id:
            return jsonify({'success': False, 'error': 'No project ID provided'}), 400
        
        # Get project details
        project_info = db.get_project_by_id(project_id)
        if not project_info:
            return jsonify({'success': False, 'error': 'Project not found'}), 404
        
        # Parse configuration
        config = json.loads(project_info['config'])
        
        # Perform synchronous scan based on source type
        if project_info['source_type'] == 'csv':
            from scanner_local import scan_csv_directory
            scan_csv_directory(config['path'], project_id)
        elif project_info['source_type'] == 'sqlite':
            from sqlite_scanner import scan_sqlite_database
            scan_sqlite_database(config['database_path'], project_id)
        elif project_info['source_type'] == 'xlsx':
            from xlsx_scanner import scan_xlsx_file
            scan_xlsx_file(config['file_path'], project_id)
        else:
            return jsonify({'success': False, 'error': f'Unsupported source type: {project_info["source_type"]}'}), 400
        
        # Update last scanned timestamp
        db.update_project_last_scanned(project_id)
        
        return jsonify({'success': True, 'message': 'Scan completed successfully'})
    except Exception as e:
        print(f"Error during scan: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/scan-status/<project_name>', methods=['GET'])
def get_scan_status(project_name):
    """Get scan status for progress monitoring (synchronous mode returns completed)"""
    try:
        # In local/synchronous mode, scans complete immediately
        # Return completed status
        projects = db.get_projects()
        project = next((p for p in projects if p['name'].lower() == project_name.lower()), None)
        
        if not project:
            return jsonify({'status': 'not_found', 'error': 'Project not found'}), 404
        
        # Get table count for the project
        tables = db.get_tables(project['id'])
        
        return jsonify({
            'status': 'completed',
            'message': f'Scan completed successfully',
            'tables_processed': len(tables),
            'table_count': len(tables)
        })
    except Exception as e:
        return jsonify({'status': 'error', 'error': str(e)}), 500

@app.route('/update_description', methods=['POST'])
def update_description():
    """Update table or column description"""
    try:
        data = request.get_json()
        desc_type = data.get('type')
        description = data.get('description', '')
        
        if desc_type == 'table':
            table_id = data.get('table_id')
            db.update_table_description(table_id, description)
        elif desc_type == 'column':
            table_id = data.get('table_id')
            column_name = data.get('column_name')
            db.update_column_description(table_id, column_name, description)
        else:
            return jsonify({'success': False, 'error': 'Invalid type'}), 400
        
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/tree')
def tree_view():
    """Tree view page"""
    try:
        projects, current_project = get_project_context()
        return render_template('tree_view.html',
                               projects=projects,
                               current_project=current_project)
    except Exception as exc:
        return f"Error: {exc}", 500


@app.route('/api/tree-data')
def get_tree_data():
    """Return hierarchical tree data for all projects"""
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        projects = db.list_projects()
        tree_data = []

        for project in projects:
            metadata, no_data = db.get_all_metadata(project['id'])
            if no_data:
                continue

            tables = []
            for table_name, table_info in metadata.items():
                table_entry = {
                    'id': table_info['id'],
                    'name': table_name,
                    'row_count': table_info.get('row_count', 0),
                    'has_phi': table_info.get('has_phi', False),
                    'columns': []
                }

                for column in table_info.get('columns', []):
                    table_entry['columns'].append({
                        'name': column.get('name'),
                        'type': column.get('type'),
                        'nullable': column.get('nullable', False),
                        'unique_count': column.get('unique_count', 0),
                        'description': column.get('description', '')
                    })

                tables.append(db.normalize_metadata_value(table_entry))

            tree_data.append(db.normalize_metadata_value({
                'id': project['id'],
                'name': project['name'],
                'source_type': project['source_type'],
                'tables': tables
            }))

        return jsonify(db.normalize_metadata_value(tree_data))
    except Exception as exc:
        print(f"Error getting tree data: {exc}")
        return jsonify({'error': str(exc)}), 500


@app.route('/api/column-details/<int:project_id>/<int:table_id>/<column_name>')
def column_details_api(project_id, table_id, column_name):
    """Return detailed column info for tree view"""
    try:
        if not db.ensure_database():
            return jsonify({'error': 'Database not initialized'}), 500

        column_info, value_info = db.get_column_details(table_id, column_name)
        project = db.get_project_by_id(project_id)
        if not project:
            return jsonify({'error': 'Project not found'}), 404

        project_config = json.loads(project['config']) if isinstance(project['config'], str) else project['config']

        # Load source data based on project type
        if project['source_type'] == 'csv':
            csv_path = Path(project_config['path']) / f"{column_info['table_name']}.csv"
            df = pd.read_csv(csv_path)
        elif project['source_type'] == 'sqlite':
            conn = sqlite3.connect(project_config['database_path'])
            df = pd.read_sql_query(f"SELECT * FROM {column_info['table_name']}", conn)
            conn.close()
        elif project['source_type'] == 'xlsx':
            df = pd.read_excel(project_config['file_path'], sheet_name=column_info['table_name'])
        else:
            return jsonify({'error': 'Unsupported source type'}), 400

        series = df[column_name]
        value_counts_raw = series.value_counts().to_dict()
        null_count = int(series.isnull().sum())
        total_rows = len(series)
        null_percentage = float((null_count / total_rows) * 100) if total_rows else 0
        sample_values = [str(v) for v in series.dropna().head(5).tolist()]
        most_common = None
        mode_series = series.mode()
        if not mode_series.empty:
            most_common = str(mode_series.iloc[0])

        stats = {
            'null_count': null_count,
            'null_percentage': null_percentage,
            'unique_count': int(series.nunique()),
            'most_common': most_common,
            'sample_values': sample_values
        }

        frequencies = [{
            'value': 'null' if key is None else str(key),
            'count': int(val),
            'description': next((item['description'] for item in value_info if item['value'] == str(key)), '')
        } for key, val in value_counts_raw.items()]

        return jsonify({
            'column': column_info,
            'stats': stats,
            'frequencies': frequencies
        })
    except Exception as exc:
        print(f"Error getting column details: {exc}")
        return jsonify({'error': str(exc)}), 500


@app.route('/erd')
def erd():
    """Display ERD for current project"""
    try:
        projects, current_project = get_project_context()
        mermaid_code = generate_mermaid_erd(current_project['id'])

        return render_template('erd.html',
                               mermaid_code=mermaid_code,
                               projects=projects,
                               current_project=current_project,
                               error=None)
    except Exception as exc:
        print(f"Error generating ERD: {exc}")
        projects, current_project = get_project_context()
        return render_template('erd.html',
                               mermaid_code='',
                               projects=projects,
                               current_project=current_project,
                               error=str(exc))

@app.route('/column/<int:table_id>/<column_name>')
def column_details(table_id, column_name):
    """Show detailed column information"""
    try:
        # Get column metadata
        column_info = db.get_column_metadata(table_id, column_name)
        if not column_info:
            return "Column not found", 404
        
        # Get table info for context
        table_info = db.get_table_by_id(table_id)
        if not table_info:
            return "Table not found", 404
        
        # Get value metadata
        value_metadata = db.get_value_metadata(table_id, column_name)
        
        return render_template('column_details.html',
                             table_name=table_info['table_name'],
                             column_name=column_name,
                             column_info=column_info,
                             value_metadata=value_metadata)
    except Exception as e:
        print(f"Error in column_details: {e}")
        return f"Error: {str(e)}", 500

@app.route('/api/value-description', methods=['POST'])
def update_value_description():
    """Update description for a specific value"""
    try:
        data = request.get_json()
        table_id = data.get('table_id')
        column_name = data.get('column_name')
        value = data.get('value')
        description = data.get('description', '')
        
        db.update_value_description(table_id, column_name, value, description)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/download-metadata')
def download_metadata():
    """Download complete metadata as JSON"""
    try:
        current_project_name = session.get('current_project')
        if not current_project_name:
            return jsonify({'error': 'No project selected'}), 400
        
        # Get project
        projects = db.list_projects()
        current_project = next((p for p in projects if p['name'] == current_project_name), None)
        if not current_project:
            return jsonify({'error': 'Project not found'}), 404
        
        # Get all metadata
        metadata, project_info = db.get_all_metadata(current_project['id'])
        
        # Create export data
        export_data = {
            'project': project_info,
            'tables': metadata,
            'export_date': datetime.now().isoformat(),
            'version': '1.0'
        }
        
        # Create temporary file
        temp_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.json')
        json.dump(export_data, temp_file, indent=2)
        temp_file.close()
        
        return send_file(temp_file.name, 
                        as_attachment=True, 
                        download_name=f'metadata_{current_project_name}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json',
                        mimetype='application/json')
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/projects', methods=['GET', 'POST', 'DELETE'])
def manage_projects():
    """Manage projects"""
    if request.method == 'GET':
        projects = db.list_projects()
        return jsonify({'projects': projects})
    
    elif request.method == 'POST':
        try:
            data = request.get_json()
            name = data.get('name')
            source_type = data.get('source_type')
            config = data.get('config', {})
            description = data.get('description', '')
            
            # Validate project
            valid, error_msg = project_manager.validate_project_config(source_type, config)
            if not valid:
                return jsonify({'success': False, 'error': error_msg}), 400
            
            # Create project in database
            project_id = db.create_project(name, source_type, json.dumps(config), description)
            
            # Add to project manager
            project_manager.add_project(name, source_type, config)
            
            return jsonify({'success': True, 'project_id': project_id})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500
    
    elif request.method == 'DELETE':
        try:
            project_id = request.args.get('id')
            if not project_id:
                return jsonify({'success': False, 'error': 'No project ID provided'}), 400
            
            # Get project info first
            project_info = db.get_project_by_id(project_id)
            if project_info:
                # Delete from project manager
                project_manager.delete_project(project_info['name'])
            
            # Delete from database
            db.delete_project(project_id)
            
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/switch-project', methods=['POST'])
def switch_project():
    """Switch current project"""
    try:
        data = request.get_json()
        project_name = data.get('project_name')
        
        if not project_name:
            return jsonify({'success': False, 'error': 'No project name provided'}), 400
        
        # Verify project exists
        projects = db.list_projects()
        project = next((p for p in projects if p['name'] == project_name), None)
        if not project:
            return jsonify({'success': False, 'error': 'Project not found'}), 404
        
        # Update session
        session['current_project'] = project_name
        
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/validate-path', methods=['POST'])
def validate_path():
    """Validate if a path exists"""
    try:
        data = request.get_json()
        raw_path = data.get('path', '')
        source_type = data.get('source_type', 'csv')

        if not raw_path:
            return jsonify({'valid': False, 'error': 'No path provided'})

        # Normalize path for cross-platform support (handle Windows-style inputs)
        normalized_path = raw_path.strip().strip('"').strip("'").replace('\\', '/')

        if not normalized_path:
            return jsonify({'valid': False, 'error': 'No path provided'})

        path_obj = Path(normalized_path)
        app_root = Path(__file__).resolve().parent

        path_candidates = []
        if path_obj.is_absolute():
            path_candidates.append(path_obj.resolve())
        else:
            # Treat as relative to app root first
            path_candidates.append((app_root / path_obj).resolve())

            # If user entered only a folder name, also try within /data
            if '/' not in normalized_path:
                path_candidates.append((app_root / 'data' / normalized_path).resolve())

        resolved_path = None
        for candidate in path_candidates:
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

        path_obj = resolved_path

        # Validate based on source type
        if source_type == 'csv':
            if not path_obj.is_dir():
                return jsonify({'valid': False, 'error': 'Path must be a directory for CSV source'})
            csv_files = list(path_obj.glob('*.csv'))
            if not csv_files:
                return jsonify({'valid': False, 'error': 'No CSV files found in directory'})
        elif source_type == 'sqlite':
            if not path_obj.is_file():
                return jsonify({'valid': False, 'error': 'Path must be a file for SQLite source'})
        
        return jsonify({
            'valid': True,
            'normalized_path': str(path_obj)
        })
    except Exception as e:
        return jsonify({'valid': False, 'error': str(e)})

@app.route('/api/ollama-models', methods=['GET'])
def get_ollama_models():
    """Get list of available Ollama models"""
    try:
        ai_base_url = os.environ.get('AI_BASE_URL', 'http://llama:11434')
        response = requests.get(f'{ai_base_url}/api/tags', timeout=5)
        if response.status_code == 200:
            data = response.json()
            models = [model['name'] for model in data.get('models', [])]
            current_model = os.environ.get('AI_MODEL', 'llama2-chat')
            return jsonify({
                'success': True,
                'models': models,
                'current': current_model
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to fetch models'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/ollama/test-connection', methods=['POST'])
def test_ollama_connection():
    """Test connection to Ollama server"""
    try:
        # Use the configured AI_BASE_URL from environment
        ai_base_url = os.environ.get('AI_BASE_URL', 'http://llama:11434')
        
        # Test connection by hitting the version endpoint
        response = requests.get(f'{ai_base_url}/api/version', timeout=5)
        
        if response.status_code == 200:
            version_data = response.json()
            return jsonify({
                'success': True,
                'message': 'Connected successfully',
                'version': version_data.get('version', 'unknown')
            })
        else:
            return jsonify({
                'success': False,
                'error': f'Server returned status code {response.status_code}'
            }), 500
    except requests.exceptions.ConnectionError:
        return jsonify({
            'success': False,
            'error': 'Unable to connect to Ollama server. Check if the server is running.'
        }), 500
    except requests.exceptions.Timeout:
        return jsonify({
            'success': False,
            'error': 'Connection timeout. Server may be slow or unreachable.'
        }), 500
    except Exception as e:
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/ollama/save-config', methods=['POST'])
def save_ollama_config():
    """Save Ollama configuration (placeholder - config stored in docker-compose.yml)"""
    try:
        data = request.get_json()
        selected_model = data.get('selected_model')
        
        # Note: In this Docker setup, AI configuration is in docker-compose.yml
        # This endpoint acknowledges the save but actual config changes require
        # updating docker-compose.yml and restarting containers
        
        return jsonify({
            'success': True,
            'message': f'Model "{selected_model}" noted. To apply: Update AI_MODEL in docker-compose.yml and restart containers.',
            'note': 'Configuration is managed via docker-compose.yml environment variables'
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/projects/<int:project_id>/ai-config', methods=['GET', 'POST'])
def project_ai_config(project_id):
    """Get or save AI configuration for a specific project"""
    try:
        if request.method == 'GET':
            # Get project details
            project = db.get_project_by_id(project_id)
            if not project:
                return jsonify({'error': 'Project not found'}), 404
            
            # Parse config
            config = json.loads(project['config']) if project['config'] else {}
            
            return jsonify({
                'use_ai_descriptions': config.get('use_ai_descriptions', False),
                'use_ai_hipaa': config.get('use_ai_hipaa', False)
            })
        
        elif request.method == 'POST':
            # Save AI config
            data = request.get_json()
            use_ai_descriptions = data.get('use_ai_descriptions', False)
            use_ai_hipaa = data.get('use_ai_hipaa', False)
            
            # Get current project config
            project = db.get_project_by_id(project_id)
            if not project:
                return jsonify({'success': False, 'error': 'Project not found'}), 404
            
            # Update config
            config = json.loads(project['config']) if project['config'] else {}
            config['use_ai_descriptions'] = use_ai_descriptions
            config['use_ai_hipaa'] = use_ai_hipaa
            
            # Save back to database
            db.update_project_config(project_id, json.dumps(config))
            
            return jsonify({
                'success': True,
                'message': 'AI settings saved successfully'
            })
    except Exception as e:
        print(f"Error in project AI config: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.errorhandler(404)
def not_found(e):
    return render_template('404.html'), 404

@app.errorhandler(500)
def internal_error(e):
    return render_template('500.html'), 500

if __name__ == '__main__':
    initialize_database()
    port = int(os.environ.get('PORT', 5000))
    debug_mode = os.environ.get('FLASK_DEBUG', '1').lower() in {'1', 'true', 'yes', 'on'}

    print("\n" + "="*50)
    print("Metadata Repository (Local Version)")
    print("="*50)
    print(f"Starting server at: http://localhost:{port}")
    print("Press Ctrl+C to stop the server")
    print("="*50 + "\n")
    app.run(host='0.0.0.0', port=port, debug=debug_mode)
