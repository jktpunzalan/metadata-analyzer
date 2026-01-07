"""
Script to download Llama models from Hugging Face
Usage: python download_model.py
"""

import os
import urllib.request
import sys

# Recommended models (pre-quantized GGUF format)
MODELS = {
    "1": {
        "name": "Llama 3.2 1B Instruct Q4_K_M",
        "url": "https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf",
        "size": "~800 MB",
        "filename": "Llama-3.2-1B-Instruct-Q4_K_M.gguf"
    },
    "2": {
        "name": "Llama 3.2 3B Instruct Q4_K_M",
        "url": "https://huggingface.co/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "size": "~2 GB",
        "filename": "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
    },
    "3": {
        "name": "Llama 2 7B Chat Q4_K_M",
        "url": "https://huggingface.co/TheBloke/Llama-2-7B-Chat-GGUF/resolve/main/llama-2-7b-chat.Q4_K_M.gguf",
        "size": "~4 GB",
        "filename": "llama-2-7b-chat.Q4_K_M.gguf"
    }
}

def download_with_progress(url, filepath):
    """Download file with progress bar"""
    def report_progress(block_num, block_size, total_size):
        downloaded = block_num * block_size
        percent = min(downloaded * 100.0 / total_size, 100)
        bars = int(percent / 2)
        sys.stdout.write(f'\r[{"=" * bars}{" " * (50 - bars)}] {percent:.1f}% ({downloaded / (1024**3):.2f} GB / {total_size / (1024**3):.2f} GB)')
        sys.stdout.flush()
    
    print(f"\nDownloading from: {url}")
    print(f"Saving to: {filepath}\n")
    
    try:
        urllib.request.urlretrieve(url, filepath, reporthook=report_progress)
        print("\n✓ Download complete!")
        return True
    except Exception as e:
        print(f"\n✗ Download failed: {e}")
        return False

def main():
    # Create models directory
    models_dir = os.path.join(os.path.dirname(__file__), 'models')
    os.makedirs(models_dir, exist_ok=True)
    
    print("=" * 60)
    print("Llama Model Downloader")
    print("=" * 60)
    print("\nAvailable models:")
    for key, model in MODELS.items():
        print(f"  {key}. {model['name']} ({model['size']})")
    
    choice = input("\nSelect model to download (1-3) or 'q' to quit: ").strip()
    
    if choice.lower() == 'q':
        print("Cancelled.")
        return
    
    if choice not in MODELS:
        print("Invalid choice.")
        return
    
    model = MODELS[choice]
    filepath = os.path.join(models_dir, model['filename'])
    
    # Check if file already exists
    if os.path.exists(filepath):
        overwrite = input(f"\n⚠ File already exists: {filepath}\nOverwrite? (y/n): ").strip().lower()
        if overwrite != 'y':
            print("Cancelled.")
            return
        os.remove(filepath)
    
    # Download
    print(f"\nDownloading {model['name']}...")
    print(f"This may take several minutes depending on your connection.")
    
    success = download_with_progress(model['url'], filepath)
    
    if success:
        print(f"\n✓ Model saved to: {filepath}")
        print(f"\nNext steps:")
        print(f"1. Update docker-compose.yml with model path:")
        print(f"   --model /models/{model['filename']}")
        print(f"2. Run: docker compose up --build -d")
    else:
        print("\n✗ Download failed. Try manual download:")
        print(f"   {model['url']}")

if __name__ == '__main__':
    main()
