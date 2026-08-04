import logging
import joblib
import pandas as pd
import os
import base64
from validator import ImageValidator
from modal_vton import IDMVtonService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("VTON_Pipeline")

def encode_image_to_base64(image_path):
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

class VTONEngine:
    def __init__(self):
        self.validator = ImageValidator()
        self.vton_service = IDMVtonService()
        
        # Load our ML Classifiers
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        gender_model_path = os.path.join(base_dir, "models", "gender_classifier", "model.joblib")
        garment_model_path = os.path.join(base_dir, "models", "garment_classifier", "model.joblib")
        
        try:
            self.gender_clf = joblib.load(gender_model_path)
            self.garment_clf = joblib.load(garment_model_path)
            logger.info("ML Models loaded successfully for VTON Context Injection.")
        except Exception as e:
            logger.error(f"Failed to load ML models: {e}")
            self.gender_clf = None
            self.garment_clf = None

    def execute_try_on(self, person_img_path: str, garment_img_path: str, product_title: str, product_brand: str, product_tags: str, is_full_body: bool = False):
        logger.info("--- Starting VTON Pipeline ---")
        
        # 1. Pre-Validation
        if not self.validator.is_valid_human(person_img_path):
            return {"error": "Invalid person image. Ensure full body/face is clearly visible."}
            
        if not self.validator.is_valid_garment(garment_img_path):
            return {"error": "Invalid garment image. Please upload a clear picture of the clothing."}
            
        # 2. Extract ML Context (Gender & Garment Type)
        gender = "Women" # Default
        garment_type = "Top" # Default
        
        if self.gender_clf and self.garment_clf:
            text_feature = f"{product_brand} {product_title} {product_tags}"
            gender = self.gender_clf.predict([text_feature])[0]
            garment_type = self.garment_clf.predict([text_feature])[0]
            logger.info(f"ML Context Extracted -> Gender: {gender}, Garment: {garment_type}")
            
        # 3. Trigger Modal Cloud GPU
        logger.info("Sending Request to Modal GPU (IDM-VTON)...")
        try:
            person_b64 = encode_image_to_base64(person_img_path)
            garment_b64 = encode_image_to_base64(garment_img_path)
        except Exception as e:
            return {"error": f"Failed to encode images: {e}"}

        # Deploy to Cloud GPU via Modal
        logger.info("Sending Request to Modal GPU (IDM-VTON)...")
        from modal_vton import app
        with app.run():
            result = self.vton_service.try_on.remote(person_b64, garment_b64, gender, garment_type, is_full_body)
        
        logger.info("VTON Complete!")
        return result

if __name__ == "__main__":
    pass
