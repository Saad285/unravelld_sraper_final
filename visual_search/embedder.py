import os
from typing import List
import modal
import openai
from dotenv import load_dotenv

# Load env variables for OpenAI
load_dotenv()

class ModalFashionCLIPEmbedder:
    """
    Cloud GPU-based image vectorization using Modal Serverless.
    Removes background and generates Marqo-FashionCLIP 512-d embeddings.
    """
    def __init__(self):
        # Lookup the deployed Modal function
        print("[Embedder] Connecting to Modal Serverless GPU...")
        self.process_fn = modal.Function.from_name("stylescout-image-embeddings", "process_images_from_urls")
        
    def get_image_embeddings_batch(self, image_urls: List[str]) -> List[List[float]]:
        """
        Sends a batch of image URLs to the Modal GPU function.
        Returns a list of 512-d float vectors (or empty list if failed).
        """
        if not image_urls:
            return []
            
        print(f"[Embedder] Sending {len(image_urls)} image(s) to Modal GPU...")
        # .remote() runs synchronously from our perspective, waiting for the cloud GPU
        results = self.process_fn.remote(image_urls)
        return results

class OpenAITextEmbedder:
    """
    Cloud-based text vectorization using OpenAI text-embedding-3-small API.
    """
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError("[OpenAI] API Key is missing. Please set OPENAI_API_KEY environment variable.")
        
        self.client = openai.Client(api_key=self.api_key)
        self.model = "text-embedding-3-small"
        
    def get_text_embedding(self, text: str) -> List[float]:
        """
        Generates a 1536-d text embedding for a single string.
        """
        if not text.strip():
            return []
            
        try:
            response = self.client.embeddings.create(
                input=text,
                model=self.model
            )
            return response.data[0].embedding
        except Exception as e:
            print(f"[OpenAI] Error generating text embedding: {str(e)}")
            return []
            
    def get_text_embeddings_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generates embeddings for a batch of texts in a single API call.
        This helps avoid OpenAI's '429 Too Many Requests' limits.
        """
        # Filter out empty strings to avoid OpenAI errors
        valid_texts = [t if t.strip() else "empty" for t in texts]
        
        if not valid_texts:
            return []
            
        try:
            response = self.client.embeddings.create(
                input=valid_texts,
                model=self.model
            )
            # OpenAI guarantees the order of returned embeddings matches the input
            return [data.embedding for data in response.data]
        except Exception as e:
            print(f"[OpenAI] Error generating batch text embeddings: {str(e)}")
            # Return empty lists as fallback
            return [[] for _ in texts]
