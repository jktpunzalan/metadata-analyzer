import os
import requests

AI_ENABLED = os.environ.get("AI_ENABLED", "").lower() in {"1", "true", "yes"}
AI_BASE_URL = os.environ.get("AI_BASE_URL", "http://localhost:11434")

print(f"AI_ENABLED env: {os.environ.get('AI_ENABLED')}")
print(f"AI_ENABLED parsed: {AI_ENABLED}")
print(f"AI_BASE_URL: {AI_BASE_URL}")

if not AI_ENABLED:
    print("AI is disabled via environment variable")
    exit(1)

if not AI_BASE_URL:
    print("AI_BASE_URL is not set")
    exit(1)

try:
    url = f"{AI_BASE_URL}/api/tags"
    print(f"\nTrying to connect to: {url}")
    response = requests.get(url, timeout=5)
    print(f"Response status: {response.status_code}")
    print(f"Response: {response.json()}")
    print(f"\nSuccess: {response.status_code == 200}")
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
