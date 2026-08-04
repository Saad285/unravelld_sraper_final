'use client';

import { useState, useEffect } from 'react';
import Image from 'next/image';
import styles from './page.module.css';

export default function DiscountsPage() {
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetchDiscounts();
  }, []);

  const fetchDiscounts = async () => {
    try {
      const res = await fetch('http://localhost:5000/api/discounts');
      const data = await res.json();
      if (data.success) {
        setProducts(data.data);
      } else {
        setError(data.error);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const formatPrice = (price) => {
    return new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 0 }).format(price);
  };

  const formatDate = (dateString) => {
    const d = new Date(dateString);
    return `${d.getDate()} ${d.toLocaleString('default', { month: 'short' })}`;
  };

  if (loading) return <div className={styles.container}><h2 className={styles.loading}>Scanning Database for Sales...</h2></div>;
  if (error) return <div className={styles.container}><h2 className={styles.error}>Error: {error}</h2></div>;

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <h1 className={styles.title}>Active Discounts & Price History</h1>
        <p className={styles.subtitle}>Track genuine sales and spot fake discounts with historical price tags.</p>
      </header>

      <div className={styles.tableWrapper}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Product</th>
              <th>Brand</th>
              <th>Current Sale</th>
              <th>Price History Timeline</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {products.map((product) => (
              <tr key={product.id} className={product.is_fake_discount ? styles.fakeRow : ''}>
                <td className={styles.productCol}>
                  <div className={styles.productInfo}>
                    <div className={styles.imageWrapper}>
                      <Image 
                        src={product.image_urls?.[0] || 'https://placehold.co/100x150/121212/ffffff?text=No+Image'} 
                        alt={product.title}
                        fill
                        className={styles.image}
                      />
                    </div>
                    <a href={product.product_url} target="_blank" rel="noopener noreferrer" className={styles.productTitle}>
                      {product.title}
                    </a>
                  </div>
                </td>
                <td className={styles.brandCol}>
                  <span className={styles.brandBadge}>{product.brand_id.replace('_', ' ')}</span>
                </td>
                <td className={styles.priceCol}>
                  <div className={styles.currentPrice}>{formatPrice(product.current_price)}</div>
                  <div className={styles.originalPrice}>{formatPrice(product.original_price)}</div>
                </td>
                <td className={styles.historyCol}>
                  <div className={styles.timeline}>
                    {product.stylescout_price_history && product.stylescout_price_history.length > 0 ? (
                      product.stylescout_price_history.map((hist, index) => (
                        <div key={hist.id} className={styles.timelineItem}>
                          <span className={styles.timelineDate}>{formatDate(hist.recorded_at)}</span>
                          <span className={styles.timelinePrice}>{formatPrice(hist.current_price)}</span>
                          {index !== product.stylescout_price_history.length - 1 && (
                            <span className={styles.timelineArrow}>→</span>
                          )}
                        </div>
                      ))
                    ) : (
                      <span className={styles.noHistory}>No previous history</span>
                    )}
                  </div>
                </td>
                <td className={styles.statusCol}>
                  {product.is_fake_discount ? (
                    <span className={styles.fakeWarning}>⚠ Fake Discount</span>
                  ) : (
                    <span className={styles.genuineBadge}>✓ Genuine Sale</span>
                  )}
                </td>
              </tr>
            ))}
            {products.length === 0 && (
              <tr>
                <td colSpan="5" className={styles.emptyState}>No discounted products found in the database.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
