require('dotenv').config();
const express = require('express');
const cors = require('cors');
const { createClient } = require('@supabase/supabase-js');
const { spawn } = require('child_process');
const path = require('path');

const app = express();
const port = process.env.PORT || 5000;

// Enable CORS and JSON parsing
app.use(cors());
app.use(express.json());

// Initialize Supabase Client
const supabaseUrl = process.env.SUPABASE_URL;
const supabaseKey = process.env.SUPABASE_KEY;

if (!supabaseUrl || !supabaseKey) {
  console.error("Missing Supabase credentials in .env");
  process.exit(1);
}

const supabase = createClient(supabaseUrl, supabaseKey);

// GET /api/products
// Fetch scraped products from Supabase with basic pagination
app.get('/api/products', async (req, res) => {
  try {
    const limit = parseInt(req.query.limit) || 50;
    const offset = parseInt(req.query.offset) || 0;

    const { data, error, count } = await supabase
      .from('stylescout_products')
      .select('*', { count: 'exact' })
      .order('created_at', { ascending: false })
      .range(offset, offset + limit - 1);

    if (error) throw error;

    res.json({
      success: true,
      data,
      total: count,
      limit,
      offset
    });
  } catch (error) {
    console.error("Error fetching products:", error.message);
    res.status(500).json({ success: false, error: error.message });
  }
});

// GET /api/brands
// Fetch scraped brands from stylescout_brands
app.get('/api/brands', async (req, res) => {
  try {
    const { data, error } = await supabase
      .from('stylescout_brands')
      .select('*')
      .order('total_products', { ascending: false });

    if (error) throw error;

    res.json({ success: true, data });
  } catch (error) {
    console.error("Error fetching brands:", error.message);
    res.status(500).json({ success: false, error: error.message });
  }
});

// GET /api/price-history
// Fetch the price history for a specific product
app.get('/api/price-history', async (req, res) => {
  try {
    const { product_url } = req.query;
    if (!product_url) {
      return res.status(400).json({ success: false, error: "Missing product_url parameter" });
    }

    const { data, error } = await supabase
      .from('stylescout_price_history')
      .select('*')
      .eq('product_url', product_url)
      .order('recorded_at', { ascending: true });

    if (error) throw error;

    res.json({ success: true, data });
  } catch (error) {
    console.error("Error fetching price history:", error.message);
    res.status(500).json({ success: false, error: error.message });
  }
});

// GET /api/discounts
// Fetch all products that are currently on sale, along with their price history
app.get('/api/discounts', async (req, res) => {
  try {
    // 1. Fetch products where current_price < original_price
    // Since Supabase lt filter compares columns if we use a raw query, 
    // it's easier to fetch everything on sale (or a large batch) and then filter,
    // or use Supabase's foreign key joining if it supports it.
    // For simplicity, we'll fetch products where current_price is less than an arbitrary large number,
    // then filter them in JS.
    
    const { data: saleProducts, error: fetchError } = await supabase
      .from('stylescout_products')
      .select(`
        *,
        stylescout_price_history (*)
      `)
      .order('created_at', { ascending: false });
      
    if (fetchError) throw fetchError;

    // Filter in JS to get only actual sales
    const actualSales = saleProducts.filter(p => p.current_price < p.original_price);
    
    // Sort the history array for each product chronologically
    actualSales.forEach(product => {
      if (product.stylescout_price_history) {
        product.stylescout_price_history.sort((a, b) => new Date(a.recorded_at) - new Date(b.recorded_at));
      } else {
        product.stylescout_price_history = [];
      }
    });

    res.json({ success: true, data: actualSales });
  } catch (error) {
    console.error("Error fetching discounts:", error.message);
    res.status(500).json({ success: false, error: error.message });
  }
});

// POST /api/analyze-discounts
// Analyzes the price history for products currently on sale to detect fake discounts
app.post('/api/analyze-discounts', async (req, res) => {
  try {
    // 1. Get all products where current_price < original_price (On Sale)
    const { data: saleProducts, error: fetchError } = await supabase
      .from('stylescout_products')
      .select('product_url, current_price, original_price')
      .lt('current_price', 9999999) // Hack to fetch where current_price < original_price
      // Supabase RPC is better for this, but we'll fetch a batch and filter in JS for simplicity
      .limit(1000);
      
    if (fetchError) throw fetchError;

    // Filter in JS: only keep real sales
    const actualSales = saleProducts.filter(p => p.current_price < p.original_price);
    
    let flaggedCount = 0;

    for (const product of actualSales) {
      // 2. Fetch history for this product
      const { data: history } = await supabase
        .from('stylescout_price_history')
        .select('*')
        .eq('product_url', product.product_url)
        .order('recorded_at', { ascending: false });

      if (!history || history.length < 2) continue; // Not enough history to judge

      // 3. Fake Discount Logic:
      // Look at the history. Did the original_price go UP right before the sale started?
      // Or was the current_price recently the SAME as the new sale price, but they inflated original_price?
      
      const latestRecord = history[0]; // The sale state
      const previousRecord = history.find(h => h.original_price !== latestRecord.original_price || h.current_price !== latestRecord.current_price);
      
      if (previousRecord) {
        // If the original price was increased within the last 14 days
        const daysDifference = (new Date(latestRecord.recorded_at) - new Date(previousRecord.recorded_at)) / (1000 * 60 * 60 * 24);
        
        if (latestRecord.original_price > previousRecord.original_price && daysDifference <= 14) {
          // Fake discount detected! 
          await supabase
            .from('stylescout_products')
            .update({ is_fake_discount: true })
            .eq('product_url', product.product_url);
            
          flaggedCount++;
        }
      }
    }

    res.json({ 
      success: true, 
      message: `Analysis complete. Flagged ${flaggedCount} fake discounts out of ${actualSales.length} items on sale.`,
      flaggedCount 
    });
  } catch (error) {
    console.error("Error analyzing discounts:", error.message);
    res.status(500).json({ success: false, error: error.message });
  }
});

// POST /api/scrape
// Trigger the scraper for a specific brand or multiple brands
app.post('/api/scrape', (req, res) => {
  const { brands } = req.body;

  if (!brands) {
    return res.status(400).json({ success: false, error: "Missing 'brands' parameter" });
  }

  // Define the path to the root directory where run_scraper.py lives
  const rootDir = path.resolve(__dirname, '../');

  console.log(`Starting scrape for brands: ${brands}`);

  // Spawn the python process
  const pythonProcess = spawn('python', ['run_scraper.py', '--brands', brands], {
    cwd: rootDir
  });

  let output = '';
  let errorOutput = '';

  pythonProcess.stdout.on('data', (data) => {
    output += data.toString();
    console.log(`[Scraper stdout]: ${data.toString().trim()}`);
  });

  pythonProcess.stderr.on('data', (data) => {
    errorOutput += data.toString();
    console.error(`[Scraper stderr]: ${data.toString().trim()}`);
  });

  pythonProcess.on('close', (code) => {
    console.log(`Scraper process exited with code ${code}`);
    if (code !== 0) {
      console.error(`Scrape failed for ${brands}`);
    } else {
      console.log(`Scrape successful for ${brands}`);
    }
  });

  // Return immediately to the client so it doesn't block (scraping takes time)
  res.json({ 
    success: true, 
    message: `Scraper started for: ${brands}. Check the backend console for logs.`,
    status: 'running'
  });
});

// Start Server
app.listen(port, () => {
  console.log(`Backend server running on http://localhost:${port}`);
});
