# StyleScout Scraper & ML Pipeline Setup Guide

This guide provides detailed instructions on how to set up, run, and maintain the StyleScout Pakistan Scraping Engine and ML Normalization Pipeline on a new machine or another project.

## 1. System Requirements
- **OS:** Windows 10/11 or Ubuntu 20.04+
- **Python:** Python 3.10 or higher
- **RAM:** Minimum 8GB (16GB recommended for ML chunks)
- **Disk Space:** 5GB+ for raw JSONL data and ML models

## 2. Initial Setup & Installation

### Step 2.1: Clone the Repository
```powershell
git clone <your-github-repo-url>
cd StyleScout_Scraper_Repo
```

### Step 2.2: Create a Virtual Environment
It is highly recommended to isolate the dependencies.
```powershell
python -m venv venv
.\venv\Scripts\activate
```

### Step 2.3: Install Dependencies
```powershell
pip install -r requirements.txt
```
*(If you haven't created a `requirements.txt` yet, these are the core libraries: `aiohttp`, `parsel`, `playwright`, `pandas`, `scikit-learn`, `openai`, `python-dotenv`)*

### Step 2.4: Install Playwright Browsers
Since Engine Class C uses browser automation to bypass Cloudflare, you must install the Chromium binaries:
```powershell
playwright install chromium
```

### Step 2.5: Environment Variables
Create a `.env` file in the root directory and add your OpenAI API key (required for the Knowledge Distillation phase).
```
OPENAI_API_KEY=sk-proj-xxxxxxxxxxxxxxxxxxxxxxx
```

---

## 3. Running the Scraping Engine (Module 1)
The scraper pulls data from 57 brands using Shopify JSON interceptors, AIOHTTP + Gemini Flash, and Playwright TLS Spoofing.

To run the scraper and gather data:
```powershell
python -m stylescout_scraper.main
```
**Output:** The scraper will generate a massive dataset at `output/scraped_products.jsonl`.

---

## 4. Running the ML Pipeline (Module 11)
Once scraping is complete, the raw data needs to be cleaned, normalized, and classified. We use a Teacher-Student ML pattern.

### Step 4.1: Generate Gold Labels (The Teacher)
*Note: You only need to run this ONCE. The results are saved permanently.*
This script samples 10,000 products and uses OpenAI GPT-4o-mini to generate perfect labels (Fashion vs Non-Fashion, Gender, and VTON Garment Type).
```powershell
python stylescout_scraper/models/fashion_classifier/generate_openai_labels.py
```
**Output:** Generates `output/openai_gold_labels.csv`.

### Step 4.2: Run the Local ML Pipeline (The Student)
This script trains local Scikit-Learn ensembles (Neural Networks, Random Forests, SVMs) on the 10,000 gold labels and predicts the remaining 115,000+ products entirely on your local CPU for free.
```powershell
python run_ml_pipeline.py
```
**Output:** Generates the final, production-ready dataset at `output/enriched_products_final.csv`.

---

## 5. Integrating with Next.js & Flutter (Database Upload)
The final `enriched_products_final.csv` is now ready to be imported into your database.

### Option A: MongoDB Atlas (Document DB)
1. Open MongoDB Compass.
2. Connect to your MongoDB Atlas Cluster.
3. Select your database (e.g., `stylescout_db`) and collection (e.g., `products`).
4. Click **Import Data** and select the `enriched_products_final.csv` file.

### Option B: Supabase (PostgreSQL DB)
We have included the `supabase_schema.sql` file that creates the optimized PostgreSQL tables with proper typing for Flutter & Next.js.
1. Open your Supabase Dashboard and go to the **SQL Editor**.
2. Copy and paste the contents of `supabase_schema.sql` and click **Run**. This will create the `products` table.
3. Go to the **Table Editor**, select the `products` table.
4. Click **Insert -> Import data from CSV** and select `output/enriched_products_final.csv`.
5. Your Supabase PostgreSQL database is now fully populated with normalized AI-enriched data!

Your Next.js Web Portal and Flutter Mobile App can now fetch this clean data instantly.
