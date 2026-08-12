"""
Module: OpenAI Knowledge Distillation (10,000 Products VTON Edition)
=====================================================================
Uses GPT-4o-mini to asynchronously generate gold standard labels for
10,000 products. This creates the training dataset for our local
Scikit-Learn ensemble models, removing the need for Modal GPU.

Cost limit enforced: ~10,000 products will cost max $0.30 - $0.50.
"""

import os
import json
import asyncio
import pandas as pd
from openai import AsyncOpenAI
from tqdm.asyncio import tqdm

# Load environment variables if needed
from dotenv import load_dotenv
load_dotenv()

# Constants
SAMPLE_SIZE = 10000
INPUT_FILE = "output/scraped_products.jsonl"
OUTPUT_FILE = "output/openai_gold_labels.csv"
MODEL = "gpt-4o-mini"
CONCURRENCY_LIMIT = 50

# Ensure API Key exists
if not os.getenv("OPENAI_API_KEY"):
    raise ValueError("OPENAI_API_KEY environment variable is required.")

client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Shared semaphore to limit concurrent API calls
sem = asyncio.Semaphore(CONCURRENCY_LIMIT)


async def label_product(index: int, product_text: str) -> dict:
    """Asynchronously calls OpenAI to label a single product."""
    async with sem:
        try:
            response = await client.chat.completions.create(
                model=MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are an expert Pakistani fashion AI for a VTON (Virtual Try-On) app. "
                            "Analyze the product text and return a JSON object with strictly these keys:\n"
                            "- is_fashion: (boolean) True if it's clothing/accessories, False if it's home, bedding, perfume, gift cards, etc.\n"
                            "- gender: (string) Must be one of: 'Men', 'Women', 'Boys', 'Girls', 'Unisex', or 'Unknown'. Use context (e.g., 'Kurta' is often Men unless it says 'Kurti' or 'Women'). If explicit gender is mentioned in text/tags, prioritize it.\n"
                            "- garment_type: (string) Must be one of: 'Top' (shirts, kurtas), 'Bottom' (pants, trousers, shalwar), 'Full Suit' (2-piece, 3-piece, dress), 'Footwear', 'Accessory' (dupatta, bags, jewelry), or 'Unknown'.\n"
                        )
                    },
                    {
                        "role": "user",
                        "content": product_text
                    }
                ],
                temperature=0.0,
                response_format={ "type": "json_object" }
            )
            
            result = json.loads(response.choices[0].message.content)
            result['index'] = index
            return result
            
        except Exception as e:
            return {'index': index, 'is_fashion': True, 'gender': 'Unknown', 'garment_type': 'Unknown', 'error': str(e)}


async def main():
    print(f"Loading {INPUT_FILE}...")
    df = pd.read_json(INPUT_FILE, lines=True)
    
    # 1. Sample 10,000 random products
    print(f"Sampling {SAMPLE_SIZE} products for Gold Labeling...")
    n_sample = min(SAMPLE_SIZE, len(df))
    sample_df = df.sample(n=n_sample, random_state=42)
    
    # Build text for LLM
    if 'category_tags' in sample_df.columns:
        tags_str = sample_df['category_tags'].apply(
            lambda x: ' '.join(x) if isinstance(x, list) else str(x) if pd.notna(x) else ''
        )
    else:
        tags_str = pd.Series('', index=sample_df.index)
    
    text_features = (
        sample_df.get('raw_title', pd.Series('', index=sample_df.index)).fillna('').astype(str) + ' | ' +
        sample_df.get('description', pd.Series('', index=sample_df.index)).fillna('').astype(str) + ' | Tags: ' +
        tags_str.fillna('').astype(str)
    )
    
    tasks = []
    print(f"Queueing {n_sample} async tasks for {MODEL}...")
    
    # Limit text length to save tokens/cost (500 chars is plenty for clothing)
    for idx, text in zip(sample_df.index, text_features):
        truncated_text = text[:500] 
        tasks.append(label_product(idx, truncated_text))
        
    print(f"Executing tasks with concurrency limit {CONCURRENCY_LIMIT}...")
    # Run with progress bar
    results = await tqdm.gather(*tasks)
    
    # Process results
    valid_results = []
    for r in results:
        valid_results.append({
            'index': r.get('index'),
            'is_fashion_label': 'Fashion' if r.get('is_fashion', True) else 'Non-Fashion',
            'gender_label': r.get('gender', 'Unknown'),
            'garment_label': r.get('garment_type', 'Unknown')
        })
        
    results_df = pd.DataFrame(valid_results).set_index('index')
    
    # Merge back to the original sample text so we can train on it
    final_df = pd.concat([sample_df, results_df], axis=1)
    
    # Save to CSV
    os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
    final_df.to_csv(OUTPUT_FILE, index=True)
    
    print(f"Success! Generated {len(valid_results)} Gold Labels.")
    print(f"Saved to {OUTPUT_FILE}")
    print(f"\nFashion Distribution:\n{final_df['is_fashion_label'].value_counts()}")
    print(f"\nGender Distribution:\n{final_df['gender_label'].value_counts()}")
    print(f"\nGarment Type Distribution:\n{final_df['garment_label'].value_counts()}")

if __name__ == "__main__":
    asyncio.run(main())
