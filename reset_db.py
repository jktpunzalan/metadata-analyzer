# reset_db.py
import sqlite3
import os

DB_PATH = 'metadata.db'


def reset_database():
    """Reset and initialize the database with all required tables"""
    # Remove existing database if it exists
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Removed existing database: {DB_PATH}")

    # Create new database and tables
    with sqlite3.connect(DB_PATH) as conn:
        c = conn.cursor()

        # Create tables_metadata
        c.execute('''
            CREATE TABLE tables_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_name TEXT NOT NULL,
                description TEXT,
                row_count INTEGER,
                source_type TEXT,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                has_phi BOOLEAN DEFAULT FALSE,
                primary_key TEXT
            )
        ''')

        # Create columns_metadata
        c.execute('''
            CREATE TABLE columns_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER,
                column_name TEXT NOT NULL,
                data_type TEXT,
                description TEXT,
                nullable BOOLEAN,
                unique_count INTEGER,
                sample_values TEXT,
                min_value TEXT,
                max_value TEXT,
                common_values TEXT,
                FOREIGN KEY (table_id) REFERENCES tables_metadata(id)
            )
        ''')

        # Create value_metadata
        c.execute('''
            CREATE TABLE value_metadata (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER,
                column_name TEXT NOT NULL,
                value TEXT NOT NULL,
                description TEXT,
                frequency INTEGER,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (table_id) REFERENCES tables_metadata(id),
                UNIQUE(table_id, column_name, value)
            )
        ''')

        conn.commit()
        print("Database initialized successfully with all required tables")


if __name__ == "__main__":
    reset_database()