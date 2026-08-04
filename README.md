# StyleScout Scraper & AI Enrichment Architecture

Welcome to the StyleScout Pakistan FYP project! This repository contains a production-grade web scraping framework and an AI enrichment pipeline that extracts, cleans, and intelligent tags clothing products from 57 Pakistani fashion brands.

## 1. System Architecture Diagram

```mermaid
graph TD
    %% Scraping Layer
    subgraph Scraping Layer
        A[Brand Configs YAML] --> B{Scraper Engines}
        B -->|Class A| C[Shopify API Extractor]
        B -->|Class B| D[AIOHTTP + Parsel Static]
        B -->|Class C| E[Playwright Dynamic]
        C --> F[Raw Data Normalization]
        D --> F
        E --> F
        F --> G[(output/scraped_products.jsonl)]
    end

    %% AI Knowledge Distillation Layer
    subgraph AI Distillation Phase 'The Teacher'
        G -.->|Sample 10,000 Products| H[OpenAI GPT-4o-mini]
        H -->|Zero-Shot Complex Reasoning| I[(openai_gold_labels.csv)]
        note1[Extracts: Fashion/Non-Fashion, \nGender, VTON Garment Type] -.-> H
    end

    %% ML Production Layer
    subgraph ML Production Phase 'The Student'
        I --> J[TF-IDF Text Vectorization]
        J --> K[Scikit-Learn Ensembles]
        G -->|125,000+ Products| L[Fast Local CPU Inference]
        K --> L
        L --> M[Module 13: Fashion Filter]
        M --> N[Module 12: Gender Classifier]
        N --> O[Module 14: Garment Classifier]
        O --> P[Module 11: Color Normalizer]
        P --> Q[Module 5: Brand Value Ranker]
        Q --> R[Module 4: Fake Discount Detector]
        R --> S[(output/enriched_products_final.csv)]
    end

    %% Styling
    classDef output fill:#f9f,stroke:#333,stroke-width:2px;
    class G,I,S output;
```

## 2. File & Directory Structure

```text
StyleScout_Scraper_Repo/
├── stylescout_scraper/                 # Core scraping framework
│   ├── core/                           # Base scrapers, schema, telemetry
│   ├── engines/                        # Shopify, Playwright, AIOHTTP+Gemini engines
│   └── models/                         # Local ML Pipeline (Zero-Hardcoding)
│       ├── fashion_filter/             # SVM + TF-IDF (Removes perfumes/irrelevant)
│       ├── gender_classifier/          # SVM + Random Forest (Men/Women/Kids/Unisex)
│       ├── garment_classifier/         # Top/Bottom/Full Suit Classifier (VTON)
│       └── color_normalizer/           # Unsupervised K-Means CIE-LAB matching
├── visual_search/                      # Visual Search (Module 7)
│   ├── fashion_clip_source/            # Marqo-FashionCLIP Vector Architecture
│   └── embedder.py                     # Embedder pipeline integration
│
├── ai_stylist_chatbot/                 # AI Stylist Chatbot (Module 6)
│   └── AI_STYLIST_README.md            # RAG Implementation Details
│
├── output/                             # Generated Data
│   ├── scraped_products.jsonl          # Raw data from scrapers
│   ├── openai_gold_labels.csv          # 10k Distillation labels from GPT-4o-mini
│   └── enriched_products_final.csv     # Final clean data for Supabase/MongoDB
│
├── supabase_schema.sql                 # Database table schemas
├── run_ml_pipeline.py                  # Executes the full ML normalization pipeline
├── run_scraper.py                      # Starts the multi-brand async scraper
└── SETUP_GUIDE.md                      # Detailed setup instructions
```

## 3. The Scraping Layer (125K+ Products)

To scrape 57 different Pakistani clothing brands robustly, we built a **Multi-Engine Async Scraping Framework**. Instead of writing 57 monolithic scripts, we centralized the architecture into 3 engine classes:

### Engine Class A: The Shopify Interceptor
Over 30% of Pakistani brands use Shopify. Instead of scraping HTML, this engine talks directly to the hidden `products.json` API endpoints. It is extremely fast and perfectly structured.

### Engine Class B: Static HTML & Google AI Fallback (Gemini 1.5 Flash)
For standard e-commerce sites, we use `aiohttp` and `parsel` to extract data via CSS selectors. However, websites frequently change their layouts. 
**The Gemini Innovation:** If our hardcoded CSS selectors fail to find a product, the engine automatically falls back to **Google Gemini 1.5 Flash**. We pass the raw DOM/HTML to the Gemini API, which acts as a self-healing parser to extract the `price`, `title`, and `images` and returns it as JSON. This guaranteed we didn't lose data when layouts broke, resulting in **125,754 products successfully scraped**.

### Engine Class C: The Playwright Automator
For heavily dynamic Single Page Applications (SPAs) that require Javascript rendering, we use asynchronous `Playwright` to simulate a real Chromium browser, handle infinite scrolling, and extract the rendered DOM.

### 🛡️ Cloudflare & Rate Limit Bypass (The 125k Breakthrough)
Previously, strict rate limits and Cloudflare Bot Protection would block our scrapers after just 250 products. To solve this, we implemented **Chrome v110 TLS Spoofing** combined with randomized asynchronous delays. This approach completely bypassed Cloudflare's bot-detection fingerprinting, allowing us to continuously scrape **125,754 products** without a single block or interruption! 🔥

---

## 3. The Post-Scraping Workflow (Zero-Hardcoding ML)

Once the scrapers finish their job, they produce a raw file `output/scraped_products.jsonl` containing ~125,000 products. This data is extremely noisy (contains home goods, perfumes, missing genders, weird color names like "Midnight Teal"). 

Instead of writing thousands of `if/else` rules or maintaining massive dictionary mapping files, we use a **Teacher-Student Machine Learning Pattern** (Knowledge Distillation) to clean and enrich the data.

### Step 1: The Teacher (Knowledge Distillation)
We run `python stylescout_scraper/models/fashion_classifier/generate_openai_labels.py`. 
This script takes a random sample of 10,000 products from our scraped dataset and sends them to OpenAI's API. The LLM acts as an expert fashion judge and labels the 10,000 items with:
1. **Is Fashion?** (True/False - drops beds/perfumes)
2. **Gender:** (Men, Women, Boys, Girls, Unisex)
3. **Garment Type:** (Top, Bottom, Full Suit, Accessory, Footwear) - *Crucial for VTON integration.*

The result is saved locally as `output/openai_gold_labels.csv`. **This is a one-time process.** You never have to pay for the OpenAI API again unless you add a completely new category of items (like Jewelry).

### Step 2: The Student (Production Inference)
We run `python run_ml_pipeline.py`. 
This script executes the following modules sequentially entirely on the Local CPU:

1. **Module 13 (Fashion Filter), Module 12 (Gender), Module 14 (Garment):** 
   - They load the 10,000 gold labels.
   - They extract Word and Character N-Grams (TF-IDF) from the product titles and descriptions.
   - They train a fast Scikit-Learn Ensemble (`RandomForest` + `LogisticRegression` + `SVM` + `MLP Neural Network`).
   - They predict the remaining 115,000 products in chunks of 5,000 in under 3 minutes with **95%+ accuracy**.

2. **Module 11 (Color Normalizer):**
   - Extracts CSS4 standard color RGB values.
   - Converts them to CIE-LAB perceptual color space.
   - Clusters them into 12 color families using K-Means.
   - Matches product text to the nearest color family using Cosine Similarity.

### 📊 Machine Learning Model Accuracies
Our Scikit-Learn Ensembles (TF-IDF + MLP Neural Net + Random Forest + SVM) achieved the following test accuracies on the 10,000-sample Gold Dataset:
- **Fashion Filter (Irrelevant Item Removal):** 98.90% Accuracy
- **Gender Classifier (Men, Women, Boys, Girls, Unisex):** 94.78% Accuracy
- **Garment Classifier (Top, Bottom, Full Suit, Footwear, Accessory):** 95.12% Accuracy 

These models are incredibly lightweight, require no GPUs for inference, and predict 125,000 items on a standard laptop CPU in under 3 minutes.

3. **Module 5 (Brand Value Ranker):**
   - Uses TF-IDF and Cosine Similarity to automatically discover fabric types (e.g., Lawn, Cotton, Khaddar) without any regex lists.
   - Calculates a percentile value score based on the price relative to the market average for that fabric.

4. **Module 4 (Fake Discount Detector):**
   - Uses `IsolationForest` anomaly detection to flag statistically improbable discounts.

### The Final Output
The pipeline produces `output/enriched_products_final.csv`. This CSV is perfectly clean, categorized, normalized, and ready to be loaded into the Admin Dashboard and Virtual Try-On (VTON) Engine. 

If you scrape the same websites next month, you **only** need to run `run_ml_pipeline.py`. The local Scikit-Learn models will automatically load the existing Gold Labels and classify the new products instantly.
