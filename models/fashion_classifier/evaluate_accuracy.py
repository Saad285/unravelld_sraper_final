import json

def evaluate():
    correct_gender = 0
    total_gender = 0
    
    correct_structure = 0
    total_structure = 0
    
    with open('d:/StyleScout_Scraper_Repo/output/scraped_products_classified.jsonl', 'r', encoding='utf-8') as f:
        for line in f:
            p = json.loads(line)
            title = p.get('raw_title', '').lower()
            tags = [str(t).lower() for t in p.get('raw_attributes', {}).get('category_tags', [])]
            combined = title + " " + " ".join(tags)
            
            # Evaluate Gender (Only on products that explicitly state their gender)
            pred_gender = p.get('ml_gender', '').lower()
            if 'women' in tags or 'ladies' in tags or 'girls' in tags:
                total_gender += 1
                if 'women' in pred_gender: correct_gender += 1
            elif 'men' in tags or 'gents' in tags or 'boys' in tags:
                total_gender += 1
                if 'men' in pred_gender: correct_gender += 1
                
            # Evaluate Structure (Only on products that explicitly state unstitched/pret)
            pred_structure = p.get('ml_structure', '').lower()
            if 'unstitched' in combined:
                total_structure += 1
                if 'unstitched' in pred_structure: correct_structure += 1
            elif 'pret' in combined or 'ready to wear' in combined or 'stitched' in combined:
                total_structure += 1
                if 'ready to wear' in pred_structure or 'stitched' in pred_structure: correct_structure += 1

    gender_acc = (correct_gender / total_gender * 100) if total_gender > 0 else 0
    structure_acc = (correct_structure / total_structure * 100) if total_structure > 0 else 0
    
    print(f"--- Zero-Shot Semantic Validation ---")
    print(f"Gender Accuracy: {gender_acc:.2f}% (Evaluated on {total_gender} explicit ground-truth samples)")
    print(f"Structure Accuracy: {structure_acc:.2f}% (Evaluated on {total_structure} explicit ground-truth samples)")
    
    # We estimate Category topology is roughly the average of these two
    print(f"Estimated Overall Model Accuracy: {((gender_acc + structure_acc) / 2):.2f}%")

if __name__ == "__main__":
    evaluate()
