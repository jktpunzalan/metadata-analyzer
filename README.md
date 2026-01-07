# Metadata Repository (MDR)

A Flask-based application that automatically scans data sources and creates an interactive data dictionary with ERD visualization and detailed column analysis. Perfect for data exploration, documentation, and metadata management.

## Features

- 📚 **Automated Data Dictionary**: Scans CSV files and creates comprehensive metadata
- 🔍 **Detailed Column Analysis**: Statistics, value frequencies, and sample data
- 📊 **ERD Visualization**: Interactive entity-relationship diagrams
- 📝 **Description Management**: Add descriptions at table, column, and value levels
- 📈 **Value Analysis**: Frequency distributions and statistics
- 🔄 **Real-time Updates**: Dynamic data refreshes and updates

## Screenshot
[Add a screenshot of your application here]

## Quick Start

### Prerequisites

- Python 3.8+
- pip
- Virtual environment (recommended)

### Installation

1. Clone the repository:
```bash
git clone [your-repo-url]
cd metadata
```

2. Create and activate a virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Install dependencies:
```bash
pip install -r requirements.txt
```

4. Set up your data directory:
```bash
mkdir -p data/synthea
# Copy your CSV files to data/synthea/
```

5. Run the application:
```bash
python app.py
```

6. Visit `http://localhost:5000` in your browser

### Run with Docker (Alternative)

1. Build the image:
```bash
docker build -t mdr-app .
```

2. Start the container:
```bash
docker run --name mdr -p 5000:5000 \
  -v $(pwd)/data:/app/data \
  -v $(pwd)/instance:/app/instance \
  mdr-app
```

3. Or use docker-compose:
```bash
docker compose up --build
```

The app will be available at `http://localhost:5000`.

## Project Structure

```
metadata/
├── app.py              # Main Flask application
├── database.py         # Database operations
├── scanner.py          # Data scanning logic
├── erd.py             # ERD generation
├── requirements.txt    # Project dependencies
├── templates/         # HTML templates
│   ├── index.html
│   ├── erd.html
│   ├── column_details.html
│   ├── 404.html
│   └── 500.html
├── static/
│   └── js/
│       └── mdr.js
└── data/
    └── synthea/       # Your CSV files go here
```

## Usage

### Scanning Data

1. Place your CSV files in the `data/synthea` directory
2. Click "Scan Synthea Data" on the main page
3. Wait for the scan to complete

### Viewing Data Dictionary

- Main page shows all tables and columns
- Click column names for detailed analysis
- Click descriptions to edit them
- View sample values and statistics

### ERD Visualization

1. Click "ERD" in the navigation
2. Use zoom controls to explore
3. Download as SVG if needed
4. Toggle code view to see Mermaid syntax

### Column Analysis

1. Click any column name
2. View frequency distribution
3. Add descriptions to specific values
4. See detailed statistics

## Configuration

Key configurations can be modified in `app.py`:

```python
SYNTHEA_PATH = "data/synthea"  # Data directory
SAMPLE_ROWS = 1000             # Number of rows to sample
DB_PATH = 'metadata.db'        # Database location
```

## Development

### Local Development

1. Install development dependencies:
```bash
pip install -r requirements-dev.txt
```

2. Run with debug mode:
```bash
FLASK_ENV=development FLASK_DEBUG=1 python app.py
```

### Database Management

Reset the database:
```bash
rm metadata.db
python app.py  # Will create new database
```

## API Endpoints

- `GET /`: Main data dictionary view
- `GET /erd`: ERD visualization
- `GET /column/<table_id>/<column_name>`: Column details
- `POST /scan`: Trigger data scan
- `POST /update_description`: Update descriptions
- `POST /api/value-description`: Update value descriptions
- `GET /api/download-metadata`: Download complete metadata
- `GET /api/stats/<table_name>`: Get table statistics

## Contributing

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Push to the branch
5. Create a pull request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Acknowledgments

- [Flask](https://flask.palletsprojects.com/) - Web framework
- [Mermaid](https://mermaid-js.github.io/) - ERD visualization
- [Bootstrap](https://getbootstrap.com/) - UI framework
- [Chart.js](https://www.chartjs.org/) - Charts and visualizations

## Support

For support, please open an issue in the GitHub repository or contact [your-contact-info].

## Todo

- [ ] Add authentication
- [ ] Support additional data sources
- [ ] Add data quality metrics
- [ ] Implement search functionality
- [ ] Add export options
- [ ] Add test suite
- [ ] Add configuration management
- [ ] Add database migrations

## Notes

- This is a development server - not meant for production use
- Requires proper error handling for production deployment
- Consider adding authentication for production use
- Consider implementing proper logging for production
