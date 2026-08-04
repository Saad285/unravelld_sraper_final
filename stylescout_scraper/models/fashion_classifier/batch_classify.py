import json
import time
from typing import List, Dict, Any
from pathlib import Path
from stylescout_scraper.pipeline.classifier import ModalGPUProductClassifier
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("batch_classifier")

def run_classification():
    input_file = Path("d:/web_scraping/output/scraped_products.jsonl")
    output_file = Path("d:/web_scraping/output/scraped_products_classified.jsonl")
    
    # Check if we already processed some
    processed_skus = set()
    if output_file.exists():
        with open(output_file, 'r', encoding='utf-8') as f:
            for line in f:
                if not line.strip(): continue
                p = json.loads(line)
                processed_skus.add(p["raw_sku"])
        logger.info(f"Resuming: found {len(processed_skus)} already classified products.")
    
    # Load all products to classify
    products_to_classify = []
    all_products = []
    
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.strip(): continue
            p = json.loads(line)
            all_products.append(p)
            if p["raw_sku"] not in processed_skus:
                products_to_classify.append(p)
                
    logger.info(f"Total products: {len(all_products)}. Remaining to classify: {len(products_to_classify)}")
    
    if not products_to_classify:
        logger.info("Everything is classified!")
        return
        
    classifier = ModalGPUProductClassifier()
    batch_size = 2000
    
    # Process in batches
    with open(output_file, 'a', encoding='utf-8') as f_out:
        for i in range(0, len(products_to_classify), batch_size):
            batch = products_to_classify[i : i + batch_size]
            logger.info(f"Sending batch {i} to {i + len(batch)} to Modal GPU...")
            
            t0 = time.time()
            try:
                results = classifier.classify_batch(batch)
            except Exception as e:
                logger.error(f"Batch failed: {e}")
                time.sleep(10)
                continue
                
            elapsed = time.time() - t0
            logger.info(f"Modal processed {len(batch)} items in {elapsed:.1f}s ({(len(batch)/elapsed):.1f} items/sec)")
            
            # Apply results and save
            for p in batch:
                res = results.get(p["raw_sku"])
                if res:
                    p["ml_gender"] = res["gender"]
                    p["ml_category"] = res["category"]
                else:
                    p["ml_gender"] = "Unknown"
                    p["ml_category"] = "Unknown"
                    
                f_out.write(json.dumps(p) + "\n")
                
            f_out.flush()
            
    logger.info("Classification complete!")

if __name__ == "__main__":
    run_classification()
