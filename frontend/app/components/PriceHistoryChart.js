'use client';

import { useState, useEffect } from 'react';
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';

export default function PriceHistoryChart({ productUrl }) {
  const [data, setData] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const fetchHistory = async () => {
      try {
        const res = await fetch(`http://localhost:5000/api/price-history?product_url=${encodeURIComponent(productUrl)}`);
        const result = await res.json();
        
        if (result.success && result.data.length > 0) {
          // Format data for Recharts
          const formatted = result.data.map(item => ({
            date: new Date(item.recorded_at).toLocaleDateString(),
            price: item.current_price,
            original: item.original_price
          }));
          setData(formatted);
        }
      } catch (err) {
        console.error("Error fetching history:", err);
      } finally {
        setLoading(false);
      }
    };
    fetchHistory();
  }, [productUrl]);

  if (loading) return <div style={{ fontSize: '0.8rem', color: '#666' }}>Loading history...</div>;
  if (data.length < 2) return <div style={{ fontSize: '0.8rem', color: '#666' }}>Not enough history to show graph.</div>;

  return (
    <div style={{ height: '120px', width: '100%', marginTop: '10px' }}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" />
          <XAxis dataKey="date" tick={{fontSize: 10, fill: '#666'}} tickMargin={5} />
          <YAxis domain={['auto', 'auto']} tick={{fontSize: 10, fill: '#666'}} width={40} />
          <Tooltip 
            contentStyle={{ backgroundColor: '#1e1e1e', border: '1px solid #333', borderRadius: '8px' }}
            itemStyle={{ color: '#fff', fontSize: '12px' }}
          />
          <Line type="stepAfter" dataKey="price" stroke="#6366f1" strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
          <Line type="stepAfter" dataKey="original" stroke="#ef4444" strokeWidth={1} strokeDasharray="5 5" dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
