'use client';

import { useState, useEffect } from 'react';
import styles from './page.module.css';

export default function AdminPage() {
  const [brands, setBrands] = useState([]);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState('');

  useEffect(() => {
    fetchBrands();
  }, []);

  const fetchBrands = async () => {
    try {
      const res = await fetch('http://localhost:5000/api/brands');
      const data = await res.json();
      if (data.success) {
        setBrands(data.data);
      }
    } catch (error) {
      console.error("Failed to fetch brands", error);
    } finally {
      setLoading(false);
    }
  };

  const triggerScrape = async (brandId) => {
    setStatus(`Starting scrape for ${brandId}...`);
    try {
      const res = await fetch('http://localhost:5000/api/scrape', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ brands: brandId })
      });
      const data = await res.json();
      
      if (data.success) {
        setStatus(`Scraping ${brandId} in background. Check backend console.`);
        // Reload brands after a bit to show updated count (naive approach for demo)
        setTimeout(fetchBrands, 5000);
      } else {
        setStatus(`Error: ${data.error}`);
      }
    } catch (error) {
      setStatus(`Error triggering scrape: ${error.message}`);
    }
  };

  const triggerAllShopify = () => {
    const shopifyBrands = brands.filter(b => b.engine_type === 'shopify').map(b => b.brand_id).join(' ');
    if (shopifyBrands) {
      triggerScrape(shopifyBrands);
    }
  };

  const runDiscountAnalysis = async () => {
    setStatus('Analyzing price history for fake discounts...');
    try {
      const res = await fetch('http://localhost:5000/api/analyze-discounts', { method: 'POST' });
      const data = await res.json();
      if (data.success) {
        setStatus(data.message);
      } else {
        setStatus(`Error: ${data.error}`);
      }
    } catch (error) {
      setStatus(`Error analyzing discounts: ${error.message}`);
    }
  };

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <h1 className={styles.title}>Scraper Control Panel</h1>
        <p className={styles.subtitle}>Trigger background scrapes and monitor database status.</p>
      </header>

      {status && (
        <div className={styles.statusBanner}>
          {status}
        </div>
      )}

      <div className={styles.actions}>
        <button onClick={triggerAllShopify} className={styles.primaryButton}>
          Scrape All Shopify Brands
        </button>
        <button onClick={runDiscountAnalysis} className={styles.primaryButton} style={{ background: '#facc15', color: '#1a1a1a' }}>
          Run Discount Analysis
        </button>
        <button onClick={fetchBrands} className={styles.secondaryButton}>
          Refresh Stats
        </button>
      </div>

      <div className={styles.tableContainer}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Brand Name</th>
              <th>Engine</th>
              <th>Total Products</th>
              <th>Last Scraped</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan="5" className={styles.loading}>Loading brands...</td></tr>
            ) : brands.map(brand => (
              <tr key={brand.brand_id}>
                <td className={styles.brandName}>{brand.brand_name}</td>
                <td><span className={styles.badge}>{brand.engine_type}</span></td>
                <td className={styles.productCount}>{brand.total_products || 0}</td>
                <td className={styles.date}>
                  {brand.last_scraped_at ? new Date(brand.last_scraped_at).toLocaleString() : 'Never'}
                </td>
                <td>
                  <button 
                    className={styles.actionButton}
                    onClick={() => triggerScrape(brand.brand_id)}
                    disabled={!brand.is_enabled}
                  >
                    Scrape Now
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
