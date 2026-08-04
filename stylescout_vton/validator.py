import cv2
import mediapipe as mp
import logging
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("VTON_Validator")

class ImageValidator:
    def __init__(self):
        try:
            self.mp_pose = mp.solutions.pose
            self.pose = self.mp_pose.Pose(
                static_image_mode=True,
                model_complexity=1,
                enable_segmentation=False,
                min_detection_confidence=0.5
            )
            self.has_mediapipe = True
        except Exception as e:
            logger.warning(f"Mediapipe not available ({e}), validator will mock success.")
            self.has_mediapipe = False

    def is_valid_human(self, image_path: str) -> bool:
        """
        Validates if the image contains a human in a clear pose suitable for VTON.
        Checks for visibility of Nose, Shoulders, and Hips.
        """
        if getattr(self, 'has_mediapipe', False) is False:
            return True
            
        if not os.path.exists(image_path):
            logger.error(f"Image not found: {image_path}")
            return False

        image = cv2.imread(image_path)
        if image is None:
            logger.error("Could not read image.")
            return False

        # Convert to RGB
        image_rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        results = self.pose.process(image_rgb)

        if not results.pose_landmarks:
            logger.warning("No human pose detected in the image.")
            return False

        landmarks = results.pose_landmarks.landmark

        # Required Landmarks
        nose = landmarks[self.mp_pose.PoseLandmark.NOSE.value]
        l_shoulder = landmarks[self.mp_pose.PoseLandmark.LEFT_SHOULDER.value]
        r_shoulder = landmarks[self.mp_pose.PoseLandmark.RIGHT_SHOULDER.value]
        l_hip = landmarks[self.mp_pose.PoseLandmark.LEFT_HIP.value]
        r_hip = landmarks[self.mp_pose.PoseLandmark.RIGHT_HIP.value]

        # Check visibility (confidence)
        threshold = 0.5
        if nose.visibility < threshold:
            logger.warning("Nose is not clearly visible.")
            return False
        if l_shoulder.visibility < threshold or r_shoulder.visibility < threshold:
            logger.warning("Shoulders are not clearly visible.")
            return False
        if l_hip.visibility < threshold or r_hip.visibility < threshold:
            logger.warning("Hips are not clearly visible. Need a half-body or full-body shot.")
            return False

        logger.info("Image passed human pose validation!")
        return True

    def is_valid_garment(self, image_path: str) -> bool:
        """
        Validates if the image contains a clear garment by running rembg.
        If the garment mask is too small or empty, it returns False.
        """
        import rembg
        from PIL import Image
        import numpy as np

        if not os.path.exists(image_path):
            logger.error(f"Garment Image not found: {image_path}")
            return False

        try:
            with open(image_path, "rb") as i:
                input_bytes = i.read()
            
            # Remove background to get the mask
            import io
            output_bytes = rembg.remove(input_bytes, only_mask=True)
            
            mask = Image.open(io.BytesIO(output_bytes)).convert("L")
            mask_np = np.array(mask)
            
            # Calculate the percentage of non-transparent pixels
            white_pixels = np.sum(mask_np > 128)
            total_pixels = mask_np.size
            
            coverage = white_pixels / total_pixels
            
            logger.info(f"Garment mask coverage: {coverage*100:.2f}%")
            
            if coverage < 0.05:
                logger.warning("Garment validation failed: The image seems empty or too small.")
                return False
                
            return True
        except Exception as e:
            logger.error(f"Garment validation error: {e}")
            return False

if __name__ == "__main__":
    validator = ImageValidator()
    # Replace with test image
    # result = validator.is_valid_human("test.jpg")
    # print(f"Validation Result: {result}")
