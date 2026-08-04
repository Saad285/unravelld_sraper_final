import Image from 'next/image';
import styles from './ProductCard.module.css';
import PriceHistoryChart from './PriceHistoryChart';

export default function ProductCard({ product }) {
  // Use the first image or a placeholder
  const imageUrl = product.image_urls && product.image_urls.length > 0 
    ? product.image_urls[0] 
    : 'https://placehold.co/400x600/121212/ffffff?text=No+Image';

  const formatPrice = (price) => {
    return new Intl.NumberFormat('en-PK', { style: 'currency', currency: 'PKR', maximumFractionDigits: 0 }).format(price);
  };

  const hasDiscount = product.original_price > product.current_price;

  return (
    <div className={styles.card}>
      <a href={product.product_url} target="_blank" rel="noopener noreferrer" className={styles.imageContainer}>
        <Image 
          src={imageUrl} 
          alt={product.title} 
          fill 
          sizes="(max-width: 768px) 100vw, (max-width: 1200px) 50vw, 33vw"
          className={styles.image}
        />
        {hasDiscount && (
          <div className={styles.discountBadge}>
            Sale
          </div>
        )}
        {product.is_fake_discount && (
          <div className={styles.fakeBadge}>
            Fake Discount ⚠
          </div>
        )}
      </a>
      
      <div className={styles.content}>
        <div className={styles.brand}>{product.brand_id.replace('_', ' ')}</div>
        <a href={product.product_url} target="_blank" rel="noopener noreferrer">
          <h3 className={styles.title}>{product.title}</h3>
        </a>
        
        <div className={styles.priceContainer}>
          <span className={styles.currentPrice}>{formatPrice(product.current_price)}</span>
          {hasDiscount && (
            <span className={styles.originalPrice}>{formatPrice(product.original_price)}</span>
          )}
        </div>

        {product.available_sizes && product.available_sizes.length > 0 && (
          <div className={styles.sizes}>
            {product.available_sizes.slice(0, 4).map(size => (
              <span key={size} className={styles.sizeBadge}>{size}</span>
            ))}
            {product.available_sizes.length > 4 && (
              <span className={styles.sizeBadge}>+{product.available_sizes.length - 4}</span>
            )}
          </div>
        )}
        
        <div className={styles.chartWrapper}>
          <PriceHistoryChart productUrl={product.product_url} />
        </div>
      </div>
    </div>
  );
}
