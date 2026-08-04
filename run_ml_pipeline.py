"""
ML Enrichment Pipeline Runner
==============================
Chains all AI modules in sequence:
  Module 13 - Fashion Filter      (TF-IDF + SVM: drops non-clothing items)
  Module 12 - Gender Classifier   (TF-IDF + SVM: per-brand Men/Women/Kids)
  Module 11 - Color Normalizer    (text-based colour mapping)
  Module  5 - Brand Value Ranker  (fabric extraction + market comparison)
  Module  4 - Fake Discount       (IsolationForest anomaly detection)

Input:  output/scraped_products.jsonl
Output: output/enriched_products_final.csv
"""

import pandas as pd
import json
from pathlib import Path

# Import our custom AI Modules
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from stylescout_scraper.models.fake_discount_detector.detect_fake_sale import FakeDiscountDetector
from stylescout_scraper.models.brand_value_ranker.rank_value import BrandValueRanker
from stylescout_scraper.models.color_normalizer.normalize_color import ColorNormalizer
from stylescout_scraper.models.gender_classifier.classify_gender import GenderClassifierML
from stylescout_scraper.models.garment_classifier.classify_garment import GarmentClassifierML
from stylescout_scraper.models.fashion_filter.filter_fashion import FashionFilterML

def load_scraped_data(jsonl_path: str) -> pd.DataFrame:
    print(f"Loading scraped data from {jsonl_path}...")
    data = []
    with open(jsonl_path, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return pd.DataFrame(data)

def run_pipeline(input_path: str, output_path: str):
    if not os.path.exists(input_path):
        print(f"Error: Could not find {input_path}. Please run the scraper first.")
        return

    df = load_scraped_data(input_path)
    if df.empty:
        print("Dataframe is empty. Scraper didn't save any products.")
        return
        
    print(f"Loaded {len(df)} products for AI Processing.")

    # 0. Fashion Filter (Module 13) — drop non-clothing items FIRST
    print("\n[Module 13] Fashion vs Non-Fashion Filter (TF-IDF + SVM)")
    fashion_filter = FashionFilterML()
    df = fashion_filter.filter_items(df)

    # 1. Gender / Demographic Classifier (Module 12) — per-brand ML
    print("\n[Module 12] Gender Classifier (TF-IDF + SVM, per-brand)")
    gender_classifier = GenderClassifierML()
    df = gender_classifier.assign_demographics(df)
    
    # 2. VTON Garment Type Classifier (Module 14)
    print("\n[Module 14] Garment Classifier (VTON Top/Bottom/Full Suit)")
    garment_classifier = GarmentClassifierML()
    df = garment_classifier.assign_garment_type(df)

    # 1. Color Normalizer (Module 11)
    print("Running Module 11: Color Normalizer...")
    color_norm = ColorNormalizer()
    df = color_norm.normalize(df)

    # 2. Brand Value Ranker (Module 5)
    print("Running Module 5: Brand Value Ranker...")
    ranker = BrandValueRanker()
    df = ranker.calculate_value_scores(df)

    # 3. Fake Discount Detector (Module 4)
    print("Running Module 4: Fake Discount Detector...")
    detector = FakeDiscountDetector()
    df = detector.fit_predict(df)

    # Clean up and Export
    print(f"Saving enriched dataset to {output_path}...")
    df.to_csv(output_path, index=False, encoding='utf-8')
    print("ML Pipeline Complete! 🎉 Data is ready for the Dashboard/Panel.")

if __name__ == "__main__":
    INPUT_FILE = "output/scraped_products.jsonl"
    OUTPUT_FILE = "output/enriched_products_final.csv"
    
    os.makedirs("output", exist_ok=True)
    run_pipeline(INPUT_FILE, OUTPUT_FILE)
