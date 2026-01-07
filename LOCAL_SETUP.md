# Local Server Setup Guide for Metadata Repository

## Overview
This guide helps you set up the Metadata Repository (MDR) on your local Windows machine with XAMPP. The application scans CSV files and creates an interactive data dictionary with ERD visualization.

## Prerequisites
- Windows OS
- Python 3.8 or higher installed
- XAMPP (for hosting, though the app runs on Flask's built-in server)
- Web browser (Chrome, Firefox, Edge recommended)

## Quick Setup (Windows)

### 1. Install Python (if not already installed)
- Download Python from https://www.python.org/downloads/
- During installation, CHECK "Add Python to PATH"
- Verify installation: Open Command Prompt and run `python --version`

### 2. Run Setup Script
```batch
cd c:\xampp\htdocs\pyMetaData-master
setup.bat
```

This script will:
- Create a Python virtual environment
- Install all required packages
- Create the instance directory for the database

### 3. Start the Server
```batch
start_server.bat
```

The server will start at http://localhost:5000

## Manual Setup (Alternative)

If the batch scripts don't work, follow these manual steps:

### 1. Create Virtual Environment
```cmd
cd c:\xampp\htdocs\pyMetaData-master
python -m venv venv
venv\Scripts\activate
```

### 2. Install Dependencies
```cmd
pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Create Instance Directory
```cmd
mkdir instance
```

### 4. Run the Application
```cmd
python app_local.py
```

## Using the Application

### First Time Use

1. **Access the Application**
   - Open your browser and go to http://localhost:5000
   - The application will automatically create a default "synthea" project

2. **Scan Sample Data**
   - Click the "Scan Data" button to analyze the CSV files in `data/synthea/`
   - This process will extract metadata from all CSV files
   - Progress will be shown in the console

3. **Explore the Data Dictionary**
   - View all tables and columns
   - Click on column names to see detailed statistics
   - Add descriptions to tables and columns by clicking on them

### Adding Your Own Data Sources

Navigate to **Admin → New Project** to register additional datasets. Each project keeps its own metadata and can be rescanned at any time.

1. **CSV Folder Projects**
   - Mount or copy your CSV files into the container (default `data/` directory is mounted in `docker-compose.yml`).
   - Enter the folder path exactly as seen inside the container, e.g. `data/my_dataset` or an absolute path (`/app/data/my_dataset`).
   - After saving the project, click **Rescan Data** to ingest the CSV files.

2. **SQLite Database Projects**
   - Place the `.db` file somewhere accessible to the container (for example, extend the `docker-compose.yml` volumes section).
   - Provide the full path, e.g. `/app/data/my_database.db`.
   - Press **Rescan Data** after saving to load tables and columns.

3. **Excel Workbook (XLSX) Projects**
   - Mount the workbook file into the container.
   - Enter the full path (e.g. `/app/data/workbook.xlsx`).
   - Rescan to process each worksheet as a table.

> **Tip:** When using the file pickers in the browser you may only see file names due to browser sandboxing. If prompted, re-enter the absolute path so the backend can access the location.

### Key Features

#### Data Dictionary
- **Tables Overview**: See all tables with row counts and column information
- **Column Details**: Click any column to view:
  - Data type and nullable status
  - Unique values count
  - Sample values
  - Min/max values for numeric columns
  - Frequency distribution for categorical data
  - Custom descriptions

#### ERD Visualization
- Click "ERD" in the navigation to view entity-relationship diagrams
- Interactive diagram with zoom controls
- Shows relationships between tables based on column names
- Download as SVG for documentation

#### Project Management
- Create multiple projects for different data sources
- Support for CSV folders, SQLite databases, and Excel files
- Switch between projects using the dropdown menu

### Adding Your Own Data

1. **CSV Files**
   - Place your CSV files in a folder (e.g., `data/your_project/`)
   - Create a new project pointing to that folder
   - Scan the data to generate metadata

2. **Creating a New Project**
   - Click "New Project" button
   - Enter project name
   - Select source type (CSV, SQLite, or Excel)
   - Provide the path to your data
   - Click "Create Project"

### Managing Descriptions

1. **Table Descriptions**
   - Click the edit icon next to any table name
   - Enter a description
   - Press Enter or click Save

2. **Column Descriptions**
   - Click on a column name to open details
   - Click the edit icon next to the description
   - Add your description and save

3. **Value Descriptions**
   - In column details view, see all unique values
   - Add descriptions for specific values (useful for codes)

## File Structure

```
pyMetaData-master/
├── app_local.py         # Main Flask application (local version)
├── scanner_local.py     # CSV scanning logic (simplified)
├── database.py          # Database operations
├── config.py           # Configuration settings
├── setup.bat           # Windows setup script
├── start_server.bat    # Windows startup script
├── instance/           # Database storage
│   └── metadata.db     # SQLite database (created on first run)
├── data/              
│   └── synthea/        # Sample CSV files
├── templates/          # HTML templates
└── static/            # CSS and JavaScript files
```

## Troubleshooting

### Common Issues

1. **"Python not found" error**
   - Ensure Python is installed and added to PATH
   - Restart Command Prompt after installation

2. **"Module not found" errors**
   - Make sure virtual environment is activated: `venv\Scripts\activate`
   - Reinstall requirements: `pip install -r requirements.txt`

3. **Database errors**
   - Delete `instance/metadata.db` to reset the database
   - The application will recreate it on next startup

4. **Port 5000 already in use**
   - Another application is using port 5000
   - Edit `app_local.py` and change the port in the last line:
     ```python
     app.run(host='0.0.0.0', port=5001, debug=True)
     ```

5. **CSV files not found**
   - Ensure CSV files are in the correct directory
   - Check file permissions
   - Verify path in project configuration

### Resetting the Application

To completely reset:
```batch
cd c:\xampp\htdocs\pyMetaData-master
del instance\metadata.db
del projects.json
python app_local.py
```

## Configuration Options

Edit `config.py` to customize:

- `SAMPLE_ROWS`: Number of rows to sample for statistics (default: 1000)
- `MAX_CONTENT_LENGTH`: Maximum file upload size (default: 100MB)
- `SECRET_KEY`: Change for production use

## Security Notes

⚠️ **For Local Use Only**: This setup is configured for local development. Do not expose to the internet without proper security measures:
- Change the SECRET_KEY in production
- Implement authentication
- Use a production WSGI server (not Flask's built-in server)
- Enable HTTPS
- Validate and sanitize all inputs

## Support

For issues or questions:
1. Check the main README.md for additional documentation
2. Review error messages in the console
3. Ensure all prerequisites are met

## Next Steps

After successful setup:
1. Explore the sample Synthea healthcare data
2. Add your own CSV datasets
3. Document your data with descriptions
4. Export metadata as JSON for sharing
5. Generate ERD diagrams for documentation

---

**Note**: This local version does not include:
- Celery/Redis background processing
- Email functionality
- AI-powered description generation

These features require additional setup and are available in the full version.
