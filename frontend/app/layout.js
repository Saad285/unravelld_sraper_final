import './globals.css';
import Link from 'next/link';

export const metadata = {
  title: 'StyleScout | Premium Pakistani Fashion Aggregator',
  description: 'Discover and compare the latest fashion from top Pakistani brands.',
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>
        <nav style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '1.5rem 2rem',
          borderBottom: '1px solid var(--border)',
          backgroundColor: 'var(--bg-secondary)',
          position: 'sticky',
          top: 0,
          zIndex: 100,
          backdropFilter: 'blur(10px)'
        }}>
          <Link href="/">
            <h1 style={{ fontSize: '1.5rem', fontWeight: 700, letterSpacing: '-0.5px' }}>
              Style<span style={{ color: 'var(--accent)' }}>Scout</span>
            </h1>
          </Link>
          <div style={{ display: 'flex', gap: '1.5rem' }}>
            <Link href="/" style={{ color: 'var(--text-secondary)', fontWeight: 500 }}>Shop</Link>
            <Link href="/discounts" style={{ color: '#facc15', fontWeight: 500 }}>Discounts</Link>
            <Link href="/admin" style={{ color: 'var(--text-secondary)', fontWeight: 500 }}>Scraper Admin</Link>
          </div>
        </nav>
        
        <main style={{ minHeight: 'calc(100vh - 80px)' }}>
          {children}
        </main>
      </body>
    </html>
  );
}
