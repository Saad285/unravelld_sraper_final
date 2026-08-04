import os
import sys

base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.append(base_dir)

from vton.vton_pipeline import VTONEngine
import logging

logging.basicConfig(level=logging.INFO)

print("Starting Self-Test of VTON Pipeline...")
engine = VTONEngine()

person_path = os.path.join(base_dir, "scratch", "test_fashion.jpg")
garment_path = os.path.join(base_dir, "scratch", "alkaram_original.jpg")

if not os.path.exists(person_path) or not os.path.exists(garment_path):
    print("Warning: Test images missing in scratch dir. Cannot run automated test.")
else:
    result = engine.execute_try_on(
        person_img_path=person_path,
        garment_img_path=garment_path,
        product_title="RTW | SHIRT & CULOTTE",
        product_brand="alkaram",
        product_tags="2-piece, summer collection"
    )
    print("\n--- Pipeline Result ---")
    print(result)

