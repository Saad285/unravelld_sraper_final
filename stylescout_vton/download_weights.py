import modal
import os

# Create or connect to a permanent Modal Cloud Volume
volume = modal.Volume.from_name("stylescout-vton-cache", create_if_missing=True)

app = modal.App("stylescout-download-weights")

image = (
    modal.Image.debian_slim(python_version="3.10")
    .pip_install("huggingface_hub", "hf_transfer")
    .env({"HF_HUB_ENABLE_HF_TRANSFER": "1"}) # Fast downloading
)

@app.function(image=image, volumes={"/cache": volume}, timeout=3600)
def download_model():
    from huggingface_hub import snapshot_download
    print("Starting fast download of IDM-VTON weights into Cloud SSD...")
    
    snapshot_download(
        repo_id="yisol/IDM-VTON",
        local_dir="/cache/IDM-VTON-weights",
        ignore_patterns=["*.msgpack", "*.h5", "coreml/*"], 
        local_dir_use_symlinks=False
    )
    
    print("Download completed! Weights are securely saved in the Modal Volume.")

if __name__ == "__main__":
    print("Triggering Cloud Download...")
    with app.run():
        download_model.remote()
