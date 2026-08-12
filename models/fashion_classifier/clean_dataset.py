import json
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("stylescout.cleaner")

def clean_dataset():
    input_file = "d:/StyleScout_Scraper_Repo/output/scraped_products_classified_finetuned.jsonl"
    output_file = "d:/StyleScout_Scraper_Repo/output/scraped_products_classified_cleaned.jsonl"
    
    # Comprehensive list of non-fashion keywords
    non_fashion_kws = [
        'bed', 'cushion', 'towel', 'quilt', 'decor', 'mug', 'home', 
        'fragrance', 'perfume', 'spray', 'mist', 'body wash', 'lotion', 
        'candle', 'diffuser', 'rug', 'mat', 'pillow', 'comforter', 'blanket'
    ]
    
    total = 0
    kept = 0
    removed = 0
    
    with open(input_file, 'r', encoding='utf-8') as f_in, open(output_file, 'w', encoding='utf-8') as f_out:
        for line in f_in:
            if not line.strip(): continue
            total += 1
            
            p = json.loads(line)
            title = p.get('raw_title', '').lower()
            tags = " ".join([str(t).lower() for t in p.get('raw_attributes', {}).get('category_tags', [])])
            combined = title + " " + tags
            
            # Check for non-fashion keywords
            is_fashion = True
            for kw in non_fashion_kws:
                # Use word boundaries for some generic words like 'bed' to avoid matching 'embedded' etc.
                # Since we are using simple 'in', 'bed' might match 'embedded', so we pad with spaces.
                # Actually, standard string match is fine but let's be careful.
                # Let's just do a simple split to check exact words.
                words = set(combined.replace('-', ' ').split())
                if kw in words:
                    is_fashion = False
                    break
                    
            # Some keywords can just be substring matched
            substring_kws = ['fragrance', 'perfume', 'cushion', 'comforter']
            for kw in substring_kws:
                if kw in combined:
                    is_fashion = False
                    break
                    
            if is_fashion:
                f_out.write(line)
                kept += 1
            else:
                removed += 1
                
    logger.info(f"Total Products: {total}")
    logger.info(f"Fashion Products Kept: {kept}")
    logger.info(f"Non-Fashion Products Removed: {removed}")

if __name__ == "__main__":
    clean_dataset()
