# celery_tasks.py
from celery import current_task
from celery_app import celery
import database as db
import scanner
import sqlite_scanner
import xlsx_scanner
import json
import os
import requests
from typing import Dict, List, Any


@celery.task(bind=True)
def scan_project_with_ai(self, project_id: int, use_ai_descriptions: bool = False, use_ai_hipaa: bool = False):
    """
    Background task to scan a project with optional AI processing
    """
    try:
        # Get project information
        project = db.get_project_by_id(project_id)
        if not project:
            raise Exception(f"Project {project_id} not found")
        
        project_name = project['name']
        source_type = project['source_type']
        config = json.loads(project['config'])
        
        # Update task state
        self.update_state(
            state='PROGRESS',
            meta={
                'current': 0,
                'total': 100,
                'status': f'Starting scan of {project_name}...',
                'project_name': project_name
            }
        )
        
        # Extract metadata based on source type
        if source_type == 'csv':
            path = config.get('path')
            metadata = scanner.extract_metadata(path, use_ai_descriptions, use_ai_hipaa, 
                                               progress_callback=lambda current, total, status: 
                                               self.update_state(
                                                   state='PROGRESS',
                                                   meta={
                                                       'current': current,
                                                       'total': total,
                                                       'status': status,
                                                       'project_name': project_name
                                                   }
                                               ))
        elif source_type == 'sqlite':
            path = config.get('database_path') or config.get('path')
            metadata = sqlite_scanner.extract_metadata(path, use_ai_descriptions, use_ai_hipaa,
                                                      progress_callback=lambda current, total, status:
                                                      self.update_state(
                                                          state='PROGRESS',
                                                          meta={
                                                              'current': current,
                                                              'total': total,
                                                              'status': status,
                                                              'project_name': project_name
                                                          }
                                                      ))
        elif source_type == 'xlsx':
            path = config.get('file_path') or config.get('path')
            metadata = xlsx_scanner.extract_metadata(path, use_ai_descriptions, use_ai_hipaa,
                                                    progress_callback=lambda current, total, status:
                                                    self.update_state(
                                                        state='PROGRESS',
                                                        meta={
                                                            'current': current,
                                                            'total': total,
                                                            'status': status,
                                                            'project_name': project_name
                                                        }
                                                    ))
        else:
            raise Exception(f"Unsupported source type: {source_type}")
        
        # Save metadata to database
        self.update_state(
            state='PROGRESS',
            meta={
                'current': 95,
                'total': 100,
                'status': 'Saving metadata to database...',
                'project_name': project_name
            }
        )
        
        db.save_metadata(metadata, project_id)
        
        # Complete the task
        return {
            'current': 100,
            'total': 100,
            'status': f'Scan completed successfully for {project_name}',
            'project_name': project_name,
            'tables_processed': len(metadata),
            'success': True
        }
        
    except Exception as e:
        # Update task state with error
        self.update_state(
            state='FAILURE',
            meta={
                'current': 0,
                'total': 100,
                'status': f'Error: {str(e)}',
                'project_name': project.get('name', 'Unknown') if 'project' in locals() else 'Unknown',
                'error': str(e)
            }
        )
        raise


@celery.task(bind=True)
def process_column_ai_descriptions(self, project_id: int, table_metadata: List[Dict[str, Any]]):
    """
    Background task to process AI descriptions for columns
    """
    try:
        project = db.get_project_by_id(project_id)
        project_name = project['name'] if project else f"Project {project_id}"
        
        # Count total columns to process
        total_columns = sum(len(table.get('columns', [])) for table in table_metadata)
        processed_columns = 0
        
        self.update_state(
            state='PROGRESS',
            meta={
                'current': 0,
                'total': total_columns,
                'status': f'Starting AI description generation for {total_columns} columns...',
                'project_name': project_name
            }
        )
        
        for table in table_metadata:
            table_name = table['table_name']
            
            for column in table.get('columns', []):
                column_name = column['column_name']
                data_type = column['data_type']
                sample_values = column.get('sample_values', [])
                
                # Update progress
                self.update_state(
                    state='PROGRESS',
                    meta={
                        'current': processed_columns,
                        'total': total_columns,
                        'status': f'Generating description for {table_name}.{column_name}...',
                        'project_name': project_name,
                        'current_column': f'{table_name}.{column_name}'
                    }
                )
                
                # Generate AI description
                description = generate_column_description_with_ai(column_name, data_type, sample_values)
                
                if description:
                    # Update column description in database
                    table_id = table['id']  # Assuming table ID is available
                    conn = db.get_connection()
                    try:
                        c = conn.cursor()
                        c.execute('''
                            UPDATE columns_metadata 
                            SET description = ? 
                            WHERE table_id = ? AND column_name = ?
                        ''', (description, table_id, column_name))
                        conn.commit()
                    finally:
                        conn.close()
                
                processed_columns += 1
        
        return {
            'current': total_columns,
            'total': total_columns,
            'status': f'AI description generation completed for {processed_columns} columns',
            'project_name': project_name,
            'processed_columns': processed_columns,
            'success': True
        }
        
    except Exception as e:
        self.update_state(
            state='FAILURE',
            meta={
                'current': processed_columns if 'processed_columns' in locals() else 0,
                'total': total_columns if 'total_columns' in locals() else 0,
                'status': f'Error processing AI descriptions: {str(e)}',
                'project_name': project_name if 'project_name' in locals() else 'Unknown',
                'error': str(e)
            }
        )
        raise


@celery.task(bind=True)
def process_column_ai_hipaa(self, project_id: int, table_metadata: List[Dict[str, Any]]):
    """
    Background task to process AI HIPAA detection for columns
    """
    try:
        project = db.get_project_by_id(project_id)
        project_name = project['name'] if project else f"Project {project_id}"
        
        # Count total columns to process
        total_columns = sum(len(table.get('columns', [])) for table in table_metadata)
        processed_columns = 0
        
        self.update_state(
            state='PROGRESS',
            meta={
                'current': 0,
                'total': total_columns,
                'status': f'Starting AI HIPAA detection for {total_columns} columns...',
                'project_name': project_name
            }
        )
        
        for table in table_metadata:
            table_name = table['table_name']
            
            for column in table.get('columns', []):
                column_name = column['column_name']
                data_type = column['data_type']
                sample_values = column.get('sample_values', [])
                
                # Update progress
                self.update_state(
                    state='PROGRESS',
                    meta={
                        'current': processed_columns,
                        'total': total_columns,
                        'status': f'Detecting HIPAA for {table_name}.{column_name}...',
                        'project_name': project_name,
                        'current_column': f'{table_name}.{column_name}'
                    }
                )
                
                # Detect HIPAA with AI
                has_phi = detect_hipaa_with_ai(column_name, data_type, sample_values)
                
                # Update column PHI status in database
                table_id = table['id']  # Assuming table ID is available
                conn = db.get_connection()
                try:
                    c = conn.cursor()
                    c.execute('''
                        UPDATE columns_metadata 
                        SET has_phi = ? 
                        WHERE table_id = ? AND column_name = ?
                    ''', (has_phi, table_id, column_name))
                    conn.commit()
                finally:
                    conn.close()
                
                processed_columns += 1
        
        return {
            'current': total_columns,
            'total': total_columns,
            'status': f'AI HIPAA detection completed for {processed_columns} columns',
            'project_name': project_name,
            'processed_columns': processed_columns,
            'success': True
        }
        
    except Exception as e:
        self.update_state(
            state='FAILURE',
            meta={
                'current': processed_columns if 'processed_columns' in locals() else 0,
                'total': total_columns if 'total_columns' in locals() else 0,
                'status': f'Error processing AI HIPAA detection: {str(e)}',
                'project_name': project_name if 'project_name' in locals() else 'Unknown',
                'error': str(e)
            }
        )
        raise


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
            sample_values_str = ', '.join(str(v) for v in sample_values[:10])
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
        
        response = requests.post(url, json=payload, timeout=180)
        if response.status_code == 200:
            result = response.json()
            generated_text = result.get('response', '').strip()
            
            # Try to extract JSON from the response
            try:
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
                
                # Look for key-value patterns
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
                
                if clean_text and len(clean_text) > 5:
                    return clean_text
                    
            except json.JSONDecodeError:
                # If JSON parsing fails, try to extract meaningful text
                if 'undetermined' in generated_text.lower():
                    return 'Undetermined'
                
                sentences = generated_text.split('.')
                if sentences and len(sentences[0].strip()) > 5:
                    return sentences[0].strip()
                elif len(generated_text) <= 200:
                    return generated_text
        
        return None
        
    except Exception as e:
        print(f"Error generating AI description: {str(e)}")
        return None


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
            sample_values_str = ', '.join(str(v) for v in sample_values[:10])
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
        
        response = requests.post(url, json=payload, timeout=180)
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
        
        return False
        
    except Exception as e:
        print(f"Error in AI HIPAA detection: {str(e)}")
        return False