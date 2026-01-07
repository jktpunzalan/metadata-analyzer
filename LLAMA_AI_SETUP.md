# Llama AI Integration Guide

This guide explains how to integrate a local Llama AI model into the Metadata Repository for AI-powered features like automatic column descriptions and PHI detection.

## Overview

The integration uses:
- **Llama model weights** (downloaded from Meta)
- **llama.cpp server** (inference engine running in Docker)
- **AI helper module** (`ai_helper.py`) for Flask integration
- **Environment variables** for configuration

## Prerequisites

1. **Meta Llama License**: Request access at https://llama.meta.com/
2. **Model Weights**: Download GGUF-quantized Llama model (recommended: Llama 3.2 3B or Llama 2 7B)
3. **Disk Space**: ~2-8 GB depending on model size
4. **RAM**: Minimum 8 GB recommended for 3B models

## Step 1: Download Model Weights

### Option A: Via Meta's Download Portal

1. Visit https://llama.meta.com/ and request access
2. Once approved, you'll receive a signed download URL via email
3. Download the model using the official download script or browser
4. Convert to GGUF format if needed (llama.cpp provides conversion tools)

### Option B: Via Hugging Face (requires authentication)

```bash
# Install huggingface-cli
pip install huggingface-hub

# Login to Hugging Face
huggingface-cli login

# Download model (example for Llama 3.2 3B)
huggingface-cli download TheBloke/Llama-3.2-3B-Instruct-GGUF \
  --local-dir models/ \
  --include "*.Q4_K_M.gguf"
```

### Option C: Manual Download

1. Download the model file directly from Meta's portal or Hugging Face
2. Place the `.gguf` file in `c:\xampp\htdocs\pyMetaData-master\models\`

**Expected file structure:**
```
pyMetaData-master/
  models/
    Meta-Llama-3.2-3B-Instruct.Q4_K_M.gguf  (or similar)
```

## Step 2: Update Docker Compose Configuration

Add the llama.cpp service to your `docker-compose.yml`:

```yaml
services:
  mdr:
    build: .
    container_name: mdr_app
    ports:
      - "5000:5000"
    volumes:
      - ./data:/app/data
      - ./instance:/app/instance
      - ./models:/app/models  # Add this line
    environment:
      - AI_ENABLED=true
      - AI_BASE_URL=http://llama:8080
      - AI_TIMEOUT=30
    depends_on:
      - llama
    restart: unless-stopped

  llama:
    image: ghcr.io/ggerganov/llama.cpp:server
    container_name: llama_ai
    command: >
      --model /models/Meta-Llama-3.2-3B-Instruct.Q4_K_M.gguf
      --host 0.0.0.0
      --port 8080
      --ctx-size 4096
      --n-gpu-layers 0
      --threads 4
    volumes:
      - ./models:/models:ro
    ports:
      - "8080:8080"
    restart: unless-stopped
```

**Configuration options:**
- `--ctx-size`: Context window size (4096 is standard)
- `--n-gpu-layers`: Number of layers to offload to GPU (0 for CPU-only)
- `--threads`: CPU threads to use
- Adjust model path to match your downloaded file

## Step 3: Enable AI Features in Flask App

Update `app_local.py` to import and use the AI helper:

```python
# Add at the top of app_local.py
from ai_helper import generate_column_description, detect_phi_column, is_ai_available

# Add route to check AI status
@app.route('/api/ai-status')
def ai_status():
    """Check if AI service is available"""
    return jsonify({
        'available': is_ai_available(),
        'enabled': os.environ.get('AI_ENABLED', 'false')
    })

# Example: Use AI in scanning process (in scanner_local.py or similar)
# When processing columns:
if is_ai_available():
    ai_description = generate_column_description(
        column_name=col_name,
        data_type=str(df[col_name].dtype),
        sample_values=df[col_name].dropna().head(5).tolist()
    )
    if ai_description:
        column_metadata['ai_description'] = ai_description
    
    # Detect PHI
    is_phi = detect_phi_column(
        column_name=col_name,
        data_type=str(df[col_name].dtype),
        sample_values=df[col_name].dropna().head(5).tolist()
    )
    column_metadata['has_phi'] = is_phi
```

## Step 4: Start the Services

```bash
# Build and start both services
docker compose up --build -d

# Check logs to ensure llama service loaded the model
docker compose logs llama

# Verify AI is accessible
curl http://localhost:8080/health
```

## Step 5: Test AI Integration

```bash
# From inside the container
docker compose exec mdr python -c "from ai_helper import is_ai_available; print('AI Available:', is_ai_available())"

# Test via API
curl http://localhost:5000/api/ai-status
```

## Troubleshooting

### Model Download Issues

**Problem**: Signed URLs return "AccessDenied"
- **Solution**: URLs expire quickly; request a fresh one from Meta's portal
- Try downloading through a browser while logged into Meta's site

**Problem**: Model file too large
- **Solution**: Use a quantized version (Q4_K_M or Q5_K_M) instead of full precision

### Container Issues

**Problem**: llama container fails to start
- Check logs: `docker compose logs llama`
- Verify model path matches the file in `models/`
- Ensure enough RAM is available

**Problem**: Out of memory errors
- Reduce context size: `--ctx-size 2048`
- Use smaller model (3B instead of 7B)
- Reduce threads: `--threads 2`

### Integration Issues

**Problem**: `is_ai_available()` returns False
- Verify AI_ENABLED=true in docker-compose.yml
- Check llama service is running: `docker compose ps`
- Test llama endpoint: `curl http://localhost:8080/health`

**Problem**: AI responses are slow
- Increase threads if you have CPU cores available
- Consider using GPU acceleration (`--n-gpu-layers`)
- Use smaller model or reduce context size

## Performance Tuning

### For CPU-only systems:
```yaml
command: >
  --model /models/Meta-Llama-3.2-3B-Instruct.Q4_K_M.gguf
  --host 0.0.0.0
  --port 8080
  --ctx-size 2048
  --threads 6
  --batch-size 512
```

### For systems with NVIDIA GPU:
```yaml
llama:
  image: ghcr.io/ggerganov/llama.cpp:server-cuda
  command: >
    --model /models/Meta-Llama-3.2-3B-Instruct.Q4_K_M.gguf
    --host 0.0.0.0
    --port 8080
    --ctx-size 4096
    --n-gpu-layers 32
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: 1
            capabilities: [gpu]
```

## Alternative: Use External AI Service

If running local Llama is not feasible, you can point to an external service:

```yaml
# In docker-compose.yml mdr service
environment:
  - AI_ENABLED=true
  - AI_BASE_URL=http://your-external-llama-server:8080
```

Or use OpenAI-compatible APIs by modifying `ai_helper.py` to use the OpenAI client.

## Security Notes

- The llama service is exposed on port 8080 by default; restrict access in production
- Model files can contain sensitive training data; ensure proper storage
- AI-generated descriptions should be reviewed before production use
- PHI detection is probabilistic; verify results manually

## Model Recommendations

| Model | Size | RAM Req | Use Case |
|-------|------|---------|----------|
| Llama 3.2 1B Q4 | ~1 GB | 4 GB | Fast, basic descriptions |
| Llama 3.2 3B Q4 | ~2 GB | 8 GB | **Recommended for most users** |
| Llama 2 7B Q4 | ~4 GB | 12 GB | Higher quality, slower |
| Llama 3 8B Q4 | ~5 GB | 16 GB | Production quality |

## Next Steps

1. Download your chosen model to `models/`
2. Update `docker-compose.yml` with correct model path
3. Run `docker compose up --build -d`
4. Test AI features in the Admin panel
5. Integrate AI calls into your scanning workflow

For questions or issues, check the llama.cpp documentation: https://github.com/ggerganov/llama.cpp
