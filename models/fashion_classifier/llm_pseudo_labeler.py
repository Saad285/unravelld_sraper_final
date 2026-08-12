import json
import random
import logging
import os

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("stylescout.llm_labeler")

# Strict Cost-Control Limit
# 3000 products using gpt-4o-mini Batch API (50% discount) will cost approx ~$0.11
MAX_PRODUCTS = 3000 
MODEL_NAME = "gpt-4o-mini"

SYSTEM_PROMPT = """You are an expert Pakistani fashion AI.
Classify the given e-commerce product into 3 categories:
1. gender: 'Men', 'Women', or 'Kids'
2. category: 'Top', 'Bottom', 'Full Body Suit', 'Shoes', or 'Accessories'
3. structure: 'Stitched', 'Unstitched Fabric', or 'Unknown'

Output ONLY valid JSON matching this schema:
{"gender": "Women", "category": "Top", "structure": "Stitched"}
"""

def create_batch_file(input_filepath, output_filepath):
    if not os.path.exists(input_filepath):
        logger.error(f"Input file not found: {input_filepath}")
        return

    logger.info("Loading raw products...")
    products = []
    with open(input_filepath, 'r', encoding='utf-8') as f:
        for line in f:
            if not line.strip(): continue
            products.append(json.loads(line))

    # Shuffle to ensure a diverse training mix across all brands
    random.seed(42)
    random.shuffle(products)
    
    # Enforce strict budget limit
    sample_products = products[:MAX_PRODUCTS]
    logger.info(f"Selected {len(sample_products)} random products to stay under 12 cents budget.")

    logger.info("Generating OpenAI Batch Tasks (.jsonl)...")
    with open(output_filepath, 'w', encoding='utf-8') as f:
        for i, p in enumerate(sample_products):
            title = p.get('raw_title', '')
            tags = p.get('raw_attributes', {}).get('category_tags', [])
            user_msg = f"Title: {title}\nTags: {', '.join(tags)}"
            
            # OpenAI Batch API Format
            batch_task = {
                "custom_id": f"product_{i}",
                "method": "POST",
                "url": "/v1/chat/completions",
                "body": {
                    "model": MODEL_NAME,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_msg}
                    ],
                    "max_tokens": 50,
                    "temperature": 0.0
                }
            }
            f.write(json.dumps(batch_task) + '\n')
            
    logger.info(f"Batch file saved to {output_filepath}")
    logger.info("Instructions for User:")
    logger.info("1. Upload this file to OpenAI dashboard (Batch API).")
    logger.info("2. It will cost approx $0.11 and finish in 24 hours.")
    logger.info("3. Download the results and save as 'gold_labels.json' for train_classifier.py")

if __name__ == "__main__":
    INPUT_PATH = "d:/StyleScout_Scraper_Repo/output/scraped_products.jsonl"
    OUTPUT_PATH = "d:/StyleScout_Scraper_Repo/output/openai_batch_tasks.jsonl"
    
    # Create output dir if not exists
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    create_batch_file(INPUT_PATH, OUTPUT_PATH)
