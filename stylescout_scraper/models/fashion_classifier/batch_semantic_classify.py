import json
import logging
import modal
import time
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("stylescout.batch")

def main():
    input_file = Path("d:/StyleScout_Scraper_Repo/output/scraped_products.jsonl")
    output_file = Path("d:/StyleScout_Scraper_Repo/output/scraped_products_classified.jsonl")
    
    if not input_file.exists():
        logger.error(f"Input file not found: {input_file}")
        return
        
    logger.info("1. Loading raw dataset...")
    products = []
    with open(input_file, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.strip(): continue
            products.append(json.loads(line))
            
    logger.info(f"Loaded {len(products)} products.")
    
    # Extract feature texts (purely for the cloud GPU to process)
    texts = []
    for p in products:
        title = p.get('raw_title', '')
        tags = [str(t).lower() for t in p.get('raw_attributes', {}).get('category_tags', [])]
        feature_text = f"{title} {' '.join(tags)}".strip()
        if not feature_text:
            feature_text = "Unknown Fashion Product"
        texts.append(feature_text)
        
    logger.info("2. Connecting to Modal Cloud GPU...")
    try:
        classifier_func = modal.Function.from_name("stylescout-image-embeddings", "semantic_classify_batch")
    except Exception as e:
        logger.error(f"Failed to connect to Modal: {e}")
        return
        
    logger.info("3. Starting Batch Semantic Classification on GPU...")
    
    # Process in chunks of 5000 to avoid Modal payload limits
    CHUNK_SIZE = 5000
    
    results = []
    start_time = time.time()
    
    for i in range(0, len(texts), CHUNK_SIZE):
        chunk = texts[i:i+CHUNK_SIZE]
        logger.info(f"Sending chunk {i} to {i+len(chunk)}...")
        
        try:
            # Synchronous call (Modal automatically handles the cloud execution)
            chunk_results = classifier_func.remote(chunk)
            results.extend(chunk_results)
        except Exception as e:
            logger.error(f"Failed to process chunk: {e}")
            # Pad with unknowns if chunk fails completely
            results.extend([{"gender": "Unknown", "category": "Unknown", "structure": "Unknown"} for _ in range(len(chunk))])
            
    duration = time.time() - start_time
    logger.info(f"Classification finished in {duration:.2f} seconds.")
    
    logger.info("4. Exporting Fully Classified Dataset...")
    
    with open(output_file, 'w', encoding='utf-8') as f:
        for p, res in zip(products, results):
            p['ml_gender'] = res['gender']
            p['ml_category'] = res['category']
            p['ml_structure'] = res['structure']
            f.write(json.dumps(p) + '\n')
            
    logger.info(f"Successfully wrote classified dataset to {output_file}")
    
if __name__ == "__main__":
    main()
