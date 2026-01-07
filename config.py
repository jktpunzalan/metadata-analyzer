# config.py - Configuration for local XAMPP deployment
import os

# Base configuration
class Config:
    # Secret key for session management
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    # Database configuration
    DATABASE_PATH = os.path.join('instance', 'metadata.db')
    
    # Data paths
    SYNTHEA_PATH = os.path.join('data', 'synthea')
    SAMPLE_ROWS = 1000
    
    # Flask configuration
    DEBUG = True
    TESTING = False
    
    # Disable Celery for local development
    USE_CELERY = False
    
    # Email configuration (optional)
    MAIL_SERVER = None
    MAIL_PORT = 587
    MAIL_USE_TLS = True
    MAIL_USERNAME = None
    MAIL_PASSWORD = None
    
    # Application settings
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024  # 100MB max file upload
    ALLOWED_EXTENSIONS = {'csv', 'xlsx', 'xls', 'db', 'sqlite', 'sqlite3'}
    
    # Pagination
    ROWS_PER_PAGE = 50
    
    @staticmethod
    def init_app(app):
        pass

class DevelopmentConfig(Config):
    DEBUG = True
    USE_CELERY = False

class ProductionConfig(Config):
    DEBUG = False
    USE_CELERY = True
    
    @classmethod
    def init_app(cls, app):
        Config.init_app(app)

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
