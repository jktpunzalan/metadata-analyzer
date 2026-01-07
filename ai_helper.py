"""
AI Helper Module for Llama Integration via Ollama
Handles AI-powered description generation and HIPAA detection
"""

import os
import requests
from typing import Optional

# Configuration from environment
AI_ENABLED = os.environ.get("AI_ENABLED", "").lower() in {"1", "true", "yes"}
AI_BASE_URL = os.environ.get("AI_BASE_URL", "http://localhost:11434")
AI_TIMEOUT = int(os.environ.get("AI_TIMEOUT", "30"))
AI_MODEL = os.environ.get("AI_MODEL", "llama2-chat")

def is_ai_available() -> bool:
    """Check if AI service is enabled and reachable"""
    if not AI_ENABLED or not AI_BASE_URL:
        return False
    
    try:
        response = requests.get(f"{AI_BASE_URL}/api/tags", timeout=5)
        return response.status_code == 200
    except:
        return False

def generate_column_description(column_name: str, data_type: str, sample_values: list) -> Optional[str]:
    """
    Generate AI-powered description for a database column
    
    Args:
        column_name: Name of the column
        data_type: Data type (e.g., 'VARCHAR', 'INT')
        sample_values: List of sample values from the column
        
    Returns:
        Generated description or None if AI is unavailable
    """
    if not is_ai_available():
        return None
    
    # Build prompt
    samples_str = ", ".join(str(v) for v in sample_values[:5])
    prompt = f"""Generate a concise, technical description for a database column with the following properties:
Column Name: {column_name}
Data Type: {data_type}
Sample Values: {samples_str}

Provide a 2-3 sentence description of what this column likely contains and its purpose."""
    
    try:
        response = requests.post(
            f"{AI_BASE_URL}/api/generate",
            json={
                "model": AI_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 150
                }
            },
            timeout=AI_TIMEOUT
        )
        response.raise_for_status()
        
        result = response.json()
        description = result.get("response", "").strip()
        return description if description else None
        
    except Exception as e:
        print(f"AI description generation failed: {e}")
        return None

def detect_phi_column(column_name: str, data_type: str, sample_values: list) -> bool:
    """
    Use AI to detect if a column contains PHI/PII data
    
    Args:
        column_name: Name of the column
        data_type: Data type
        sample_values: Sample values from the column
        
    Returns:
        True if column likely contains PHI, False otherwise
    """
    if not is_ai_available():
        # Fallback to basic keyword detection
        phi_keywords = ['ssn', 'social_security', 'dob', 'date_of_birth', 'birthdate',
                       'patient', 'mrn', 'medical_record', 'phone', 'email', 'address',
                       'zip', 'postal', 'driver', 'license', 'passport']
        return any(kw in column_name.lower() for kw in phi_keywords)
    
    samples_str = ", ".join(str(v) for v in sample_values[:5])
    prompt = f"""Analyze if this database column contains Protected Health Information (PHI) or Personally Identifiable Information (PII):
Column Name: {column_name}
Data Type: {data_type}
Sample Values: {samples_str}

Answer with ONLY 'YES' or 'NO':"""
    
    try:
        response = requests.post(
            f"{AI_BASE_URL}/api/generate",
            json={
                "model": AI_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 10
                }
            },
            timeout=AI_TIMEOUT
        )
        response.raise_for_status()
        
        result = response.json()
        answer = result.get("response", "").strip().upper()
        return answer.startswith("YES")
        
    except Exception as e:
        print(f"AI PHI detection failed: {e}")
        # Fallback to keyword detection
        phi_keywords = ['ssn', 'social_security', 'dob', 'patient', 'mrn', 'phone', 'email']
        return any(kw in column_name.lower() for kw in phi_keywords)

def generate_table_description(table_name: str, column_names: list) -> Optional[str]:
    """
    Generate AI-powered description for a database table
    
    Args:
        table_name: Name of the table
        column_names: List of column names in the table
        
    Returns:
        Generated description or None if AI is unavailable
    """
    if not is_ai_available():
        return None
    
    columns_str = ", ".join(column_names[:10])
    prompt = f"""Generate a concise description for a database table:
Table Name: {table_name}
Columns: {columns_str}

Provide a 2-3 sentence description of what this table likely stores and its purpose."""
    
    try:
        response = requests.post(
            f"{AI_BASE_URL}/api/generate",
            json={
                "model": AI_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 150
                }
            },
            timeout=AI_TIMEOUT
        )
        response.raise_for_status()
        
        result = response.json()
        description = result.get("response", "").strip()
        return description if description else None
        
    except Exception as e:
        print(f"AI table description generation failed: {e}")
        return None
