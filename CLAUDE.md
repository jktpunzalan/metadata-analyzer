# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development Commands

### Running the Application
```bash
# Activate virtual environment first
source venv/bin/activate

# Run in foreground
python app.py

# Run in background
source venv/bin/activate && python app.py &
```
The application runs on `http://127.0.0.1:5000` by default with Flask's debug mode enabled.

### Process Management
```bash
# Check if Flask app is running
ps aux | grep "python app.py"

# Test if app is responding
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5000

# Stop background process
pkill -f "python app.py"
```

### Background Processing Services

The application uses Celery for background processing with Redis as the message broker.

#### Starting Services
```bash
# 1. Start Redis (using Docker)
docker run -d --name mdr_redis -p 6379:6379 redis:7-alpine

# 2. Start Celery Worker (processes background tasks)
source venv/bin/activate
venv/bin/python -m celery -A celery_app.celery worker --loglevel=info > celery.log 2>&1 &

# 3. Start Flower Monitoring Dashboard (optional)
venv/bin/python -m celery -A celery_app.celery flower --address=127.0.0.1 --port=5555 > flower.log 2>&1 &

# 4. Start Flask Application
source venv/bin/activate && python app.py &
```

#### Stopping Services
```bash
# Stop Flask application
pkill -f "python app.py"

# Stop Celery worker
pkill -f "celery.*worker"

# Stop Flower dashboard
pkill -f "celery.*flower"

# Stop Redis container
docker stop mdr_redis && docker rm mdr_redis
```

#### Service Status Checks
```bash
# Check Flask application
curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5000

# Check Celery worker
ps aux | grep "celery.*worker"

# Check Flower dashboard
curl -s -o /dev/null -w "%{http_code}" http://localhost:5555

# Check Redis
docker ps | grep redis
```

#### Service URLs
- **Flask Application**: http://127.0.0.1:5000 (main web interface)
- **Flower Dashboard**: http://localhost:5555 (Celery task monitoring)
- **Redis**: localhost:6379 (message broker, no web interface)

### Database Management
```bash
# Reset database (removes existing instance/metadata.db)
rm instance/metadata.db
python app.py  # Will create new database

# Database is automatically created on first run
# Location: instance/metadata.db (SQLite)
```

### Data Processing
```bash
# Place CSV files in data/synthea/ directory
# Use web interface to scan data or trigger programmatically
```

## Architecture Overview

This is a Flask-based metadata repository (MDR) application that supports multiple projects with different data sources. It can scan CSV files and SQLite databases to create interactive data dictionaries with ERD visualization.

### Core Components

- **app.py**: Main Flask application with routes for web interface, scanning, and API endpoints
- **database.py**: SQLite database operations for metadata storage (projects, tables_metadata, columns_metadata, value_metadata)
- **scanner.py**: CSV file analysis and metadata extraction with multi-project support
- **sqlite_scanner.py**: SQLite database analysis and metadata extraction
- **projects.py**: Project configuration and management system
- **erd.py**: Entity-relationship diagram generation using Mermaid syntax
- **templates/**: HTML templates for web interface (index.html, erd.html, column_details.html)
- **static/js/mdr.js**: Frontend JavaScript for interactive features and project management

### Database Schema

Four main tables:
- `projects`: Project configuration and settings (name, source_type, config, description)
- `tables_metadata`: Table-level metadata (name, description, row count, PHI detection) linked to projects
- `columns_metadata`: Column-level metadata (data types, statistics, sample values)
- `value_metadata`: Value-level metadata (descriptions, frequencies for categorical data)

### Key Configuration

```python
# In scanner.py
SYNTHEA_PATH = "data/synthea"  # CSV files location
SAMPLE_ROWS = 1000             # Rows sampled for analysis

# In database.py
DB_PATH = 'instance/metadata.db'        # SQLite database location (separated from source code)
```

### Data Flow

1. **Projects**: Create projects with different data sources (CSV folders or SQLite databases)
2. **Scanning**: Scanner analyzes data sources based on project configuration
3. **Storage**: Metadata stored in SQLite database with project association
4. **Interface**: Web interface displays data dictionary with project selection
5. **ERD**: Generation analyzes relationships between tables within each project

### Multi-Project Support

The application now supports multiple projects with different data sources:

- **CSV Projects**: Point to folders containing CSV files
- **SQLite Projects**: Point to SQLite database files
- **Project Management**: Web interface for creating, switching, and managing projects
- **Session Support**: Current project selection is maintained in user session
- **File Picker**: Browse buttons for easy folder/file selection with manual input fallback
- **Path Validation**: Server-side validation ensures paths exist before project creation

### API Endpoints

- `POST /scan`: Trigger data scanning for current project
- `POST /update_description`: Update table/column descriptions
- `POST /api/value-description`: Update value-level descriptions
- `GET /api/download-metadata`: Export complete metadata as JSON for current project
- `GET /api/stats/<table_name>`: Get table statistics for current project
- `GET /api/projects`: List all projects
- `POST /api/projects`: Create new project
- `DELETE /api/projects/<id>`: Delete project
- `POST /api/switch-project`: Switch current project
- `POST /api/validate-path`: Validate file or directory path existence

### Development Notes

- Application creates default 'synthea' project if none exist
- PHI detection looks for columns containing 'ssn', 'passport', 'driver_license', 'birthdate'
- Supports large CSV files by sampling data for analysis
- SQLite scanner uses SQL queries for metadata extraction
- Relationship detection in ERD uses column name patterns and ID matching
- Frontend uses Bootstrap 5 and Chart.js for visualizations
- Project configurations stored in JSON format within database
- Session management for current project selection
- File picker uses HTML5 directory/file input with browser security handling
- Manual path input available as fallback for file picker limitations