# AI Integration Guide - Metadata Repository

## Overview

The Metadata Repository now includes **AI-powered metadata generation** using a local Llama 2 7B Chat model via Ollama. This enables automatic generation of descriptions for tables, columns, and intelligent PHI/PII detection.

## What's Integrated

### ✅ Implemented Features

1. **Automatic Column Descriptions**
   - AI analyzes column names, data types, and sample values
   - Generates human-readable 2-3 sentence descriptions
   - Example: `patient_id` → "Stores unique identifiers for patients in alphanumeric format (PAT001, PAT002, etc.)"

2. **Automatic Table Descriptions**
   - AI analyzes table names and column lists
   - Generates contextual descriptions of table purpose
   - Example: `patients` table → "Stores individual patient information including demographics and contact details"

3. **AI-Powered PHI Detection**
   - Intelligent detection of Protected Health Information
   - Goes beyond keyword matching to understand context
   - Fallback to keyword detection if AI is unavailable

4. **Seamless Integration**
   - Automatically activates when scanning new data sources
   - Falls back gracefully if AI service is unavailable
   - Progress indicators during AI generation

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                 Metadata Repository App                  │
│                   (Flask, Port 5000)                     │
│                                                          │
│  ┌──────────────┐      ┌─────────────────────────┐     │
│  │ scanner_local│ ───> │ ai_helper.py            │     │
│  │              │      │ - is_ai_available()     │     │
│  │ Scans CSV/   │      │ - generate_column_desc()│     │
│  │ SQLite/XLSX  │      │ - detect_phi_column()   │     │
│  └──────────────┘      │ - generate_table_desc() │     │
│                        └─────────────────────────┘     │
│                                 │                        │
│                                 │ HTTP API calls         │
│                                 ▼                        │
└─────────────────────────────────────────────────────────┘
                                  │
                                  │
                          ┌───────▼────────┐
                          │  Ollama Server │
                          │  (Port 11434)  │
                          │                │
                          │  Llama 2 7B    │
                          │  Chat Model    │
                          └────────────────┘
```

## Configuration

### Environment Variables

Set in `docker-compose.yml`:

```yaml
environment:
  - AI_ENABLED=true                    # Enable/disable AI features
  - AI_BASE_URL=http://llama:11434     # Ollama service URL
  - AI_TIMEOUT=120                     # Timeout in seconds (120s for CPU)
  - AI_MODEL=llama2-chat               # Model name in Ollama
```

### Performance Settings

**Current Configuration (CPU-based):**
- Model: Llama 2 7B Chat (Q4_K_M quantized)
- Inference Time: 15-30 seconds per request
- Timeout: 120 seconds
- Suitable for: Small to medium datasets (< 50 columns)

**Optimization Options:**

1. **Use Smaller Model** (Faster inference):
   ```bash
   # Download Llama 3.2 1B or 3B
   docker exec llama_ai ollama pull llama3.2:1b
   
   # Update docker-compose.yml:
   AI_MODEL=llama3.2:1b
   ```

2. **GPU Acceleration** (If available):
   - Add NVIDIA GPU support to Ollama container
   - Model loading: ~2-5 seconds
   - Inference: ~1-3 seconds per request

3. **Disable AI for Large Datasets**:
   ```yaml
   AI_ENABLED=false  # Scanning will use keyword-based methods
   ```

## Usage

### Automatic During Scanning

When you scan a new database/CSV folder, AI automatically generates metadata:

```python
# In Docker container
docker exec mdr_app python -c "from scanner_local import scan_csv_directory; scan_csv_directory('data/my_data', project_id=1)"
```

**Output Example:**
```
Processing table 1 of 5: patients.csv...
  Generating AI description for table patients...
  ✓ AI description generated
  Found 12 columns, processing metadata...
  Processing column 1 of 12: patient_id
    Generating AI description...
    ✓ AI description generated
  Processing column 2 of 12: social_security_number
    Generating AI description...
    ✓ AI description generated
    [PHI Detected: YES]
...
```

### Manual API Usage

You can also use AI functions directly:

```python
from ai_helper import generate_column_description, detect_phi_column

# Generate column description
description = generate_column_description(
    column_name="email_address",
    data_type="VARCHAR",
    sample_values=["user@example.com", "admin@company.org"]
)
print(description)
# Output: "This column stores email addresses in standard format..."

# Detect PHI
is_phi = detect_phi_column(
    column_name="ssn",
    data_type="VARCHAR",
    sample_values=["123-45-6789", "987-65-4321"]
)
print(f"Contains PHI: {is_phi}")  # Output: True
```

### Via Web Interface

1. **Navigate to Admin Panel**: http://localhost:5000/admin
2. **Create New Project**: Upload CSV/SQLite/XLSX data
3. **Scan Data**: AI will automatically generate descriptions
4. **View Results**: Browse tree view or table details to see AI-generated metadata

## Testing AI Integration

Run the comprehensive test suite:

```bash
docker exec mdr_app python test_ai.py
```

**Expected Output:**
```
╔══════════════════════════════════════════════════════════╗
║               AI INTEGRATION TEST SUITE                 ║
╚══════════════════════════════════════════════════════════╝

AI Connection........................... ✓ PASS
Column Description...................... ✓ PASS
PHI Detection........................... ✓ PASS
Table Description....................... ✓ PASS

Total: 4/4 tests passed
🎉 All tests passed!
```

## Monitoring & Troubleshooting

### Check AI Status

```bash
# Verify AI service is running
docker compose ps

# Check Ollama models
docker exec llama_ai ollama list

# Test Ollama API
docker exec mdr_app python -c "from ai_helper import is_ai_available; print(is_ai_available())"
```

### Common Issues

**1. AI Timeout Errors**
```
Error: HTTPConnectionPool... Read timed out
```
**Solution**: Increase `AI_TIMEOUT` in docker-compose.yml (e.g., 180 or 240 seconds)

**2. Slow Inference**
```
AI taking 45+ seconds per request
```
**Solutions**:
- Switch to smaller model (Llama 3.2 1B or 3B)
- Add GPU acceleration
- Temporarily disable AI for large datasets

**3. AI Service Unavailable**
```
AI Available: False
```
**Solutions**:
- Check containers: `docker compose ps`
- Restart Ollama: `docker compose restart llama`
- Check logs: `docker logs llama_ai`

**4. Out of Memory**
```
Container llama_ai exited (137)
```
**Solutions**:
- Use smaller model
- Reduce Docker memory allocation
- Close other applications

### Logs & Debugging

```bash
# View app logs
docker logs mdr_app --tail 100

# View Ollama logs
docker logs llama_ai --tail 100

# Interactive debugging
docker exec -it mdr_app bash
python
>>> from ai_helper import *
>>> is_ai_available()
```

## Performance Benchmarks

Based on Llama 2 7B Chat Q4_K_M on CPU (Intel i5/i7):

| Operation              | Time (seconds) | Notes                    |
|------------------------|----------------|--------------------------|
| Model Loading (first)  | 30-35          | One-time per container   |
| Column Description     | 15-25          | Depends on prompt length |
| PHI Detection          | 5-10           | Short yes/no response    |
| Table Description      | 20-30          | Multiple columns         |
| Full Table (20 cols)   | 300-500        | Parallelizable in future |

## Best Practices

### 1. Scanning Strategy

**For Small Datasets (< 20 tables, < 50 columns each):**
- Enable AI for full automatic description generation
- AI_TIMEOUT=120 is sufficient

**For Medium Datasets (20-100 tables):**
- Enable AI but scan in batches
- Consider using smaller/faster model
- AI_TIMEOUT=180 recommended

**For Large Datasets (100+ tables):**
- Disable AI initially: `AI_ENABLED=false`
- Scan to get structure quickly
- Selectively regenerate descriptions for important tables via Admin UI

### 2. Description Quality

**Good Results:**
- Columns with descriptive names: `customer_email`, `order_total`
- Diverse sample values: Different formats, ranges
- Standard data types: VARCHAR, INT, DATE

**Poor Results:**
- Cryptic names: `col1`, `field_x`
- Uniform sample values: All nulls, all zeros
- Binary/encrypted data

### 3. Cost-Benefit Analysis

**Enable AI When:**
- ✅ Documenting new/unknown databases
- ✅ Creating data dictionaries for stakeholders
- ✅ Compliance documentation (HIPAA, GDPR)
- ✅ Datasets with poor existing documentation

**Disable AI When:**
- ❌ Quick schema inspection
- ❌ Very large databases (>10,000 columns)
- ❌ Time-sensitive operations
- ❌ Resource-constrained environments

## Future Enhancements

Planned improvements:

1. **Parallel Processing**: Generate multiple descriptions simultaneously
2. **Caching**: Store AI responses to avoid re-generation
3. **Batch Mode**: Queue requests for efficiency
4. **Custom Prompts**: User-defined prompt templates
5. **Fine-tuning**: Train on domain-specific terminology
6. **GPU Support**: Native CUDA acceleration

## API Reference

### `is_ai_available() -> bool`
Check if AI service is reachable.

**Returns**: `True` if Ollama is responding, `False` otherwise

---

### `generate_column_description(column_name, data_type, sample_values) -> Optional[str]`
Generate AI description for a database column.

**Parameters**:
- `column_name` (str): Column name
- `data_type` (str): Data type (e.g., 'VARCHAR', 'INT')
- `sample_values` (list): List of sample values

**Returns**: Generated description string or `None` if unavailable

---

### `detect_phi_column(column_name, data_type, sample_values) -> bool`
Detect if column contains PHI/PII.

**Parameters**:
- `column_name` (str): Column name
- `data_type` (str): Data type
- `sample_values` (list): Sample values

**Returns**: `True` if likely contains PHI, `False` otherwise

---

### `generate_table_description(table_name, column_names) -> Optional[str]`
Generate AI description for a database table.

**Parameters**:
- `table_name` (str): Table name
- `column_names` (list): List of column names

**Returns**: Generated description string or `None` if unavailable

## Support & Resources

- **Ollama Documentation**: https://github.com/ollama/ollama
- **Llama Model Info**: https://llama.meta.com/
- **llama.cpp**: https://github.com/ggerganov/llama.cpp

## Summary

The AI integration provides powerful automatic metadata generation capabilities while maintaining backward compatibility. The system gracefully degrades to keyword-based methods if AI is unavailable, ensuring reliability across different deployment scenarios.

**Key Advantages:**
- 🤖 Automatic, intelligent metadata generation
- 🔒 Privacy-preserving (runs locally, no external APIs)
- ⚡ Configurable performance/accuracy tradeoffs
- 🔄 Seamless fallback to non-AI methods
- 📊 Comprehensive testing and monitoring tools

For questions or issues, check the troubleshooting section or review container logs.
