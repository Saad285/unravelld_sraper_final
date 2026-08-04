import ProductCard from './components/ProductCard';
import styles from './page.module.css';

async function getProducts() {
  // Fetch from the Node.js backend
  // In a real app, you'd use an absolute URL or env variable
  try {
    const res = await fetch('http://localhost:5000/api/products?limit=24', { 
      cache: 'no-store' // Always fetch latest for this demo
    });
    if (!res.ok) throw new Error('Failed to fetch data');
    return res.json();
  } catch (error) {
    console.error(error);
    return { data: [], total: 0 };
  }
}

export default async function Home() {
  const { data: products, total } = await getProducts();

  return (
    <div className={styles.container}>
      <header className={styles.header}>
        <div className={styles.heroContent}>
          <h1 className={styles.title}>The Latest in <span className={styles.highlight}>Pakistani Fashion</span></h1>
          <p className={styles.subtitle}>Aggregating the best styles from top brands, instantly.</p>
        </div>
      </header>

      <div className={styles.controls}>
        <p className={styles.resultsCount}>Showing {products?.length || 0} of {total || 0} products</p>
      </div>

      {products && products.length > 0 ? (
        <div className={styles.grid}>
          {products.map((product) => (
            <ProductCard key={product.id || product.product_url} product={product} />
          ))}
        </div>
      ) : (
        <div className={styles.emptyState}>
          <h2>No products found</h2>
          <p>Make sure the backend is running and you have scraped some brands!</p>
        </div>
      )}
    </div>
  );
}
