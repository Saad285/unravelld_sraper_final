import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

class FakeDiscountDetector:
    """
    Module 4: ML-Based Fake Discount Detector
    
    This module analyzes a 60-day rolling price history for a product.
    Brands often artificially inflate prices right before a 'sale' to 
    claim a massive discount percentage. This model uses IsolationForest 
    anomaly detection to determine if the claimed 'original price' is genuine
    or a fraudulent spike.
    """
    
    def __init__(self, contamination=0.1):
        # We expect about 10% of price spikes to be potential anomalies
        self.model = IsolationForest(contamination=contamination, random_state=42)
        
    def detect_fraudulent_discount(self, price_history: list[dict], current_sale_price: float, claimed_original_price: float) -> dict:
        """
        Analyzes the price history to determine if the discount is real.
        
        Args:
            price_history: List of dicts [{'date': '2026-06-01', 'price': 4500}, ...] 
                           representing the last 60 days.
            current_sale_price: The price being sold at right now (e.g. 3000)
            claimed_original_price: The price crossed out on the website (e.g. 6000)
            
        Returns:
            Dictionary with the verdict ('Genuine Sale' or 'Inflated Price'),
            the true historical median price, and the actual savings.
        """
        if len(price_history) < 10:
            return {
                "verdict": "Insufficient Data",
                "reason": "Needs at least 10 days of price history to run anomaly detection.",
                "true_original_price": claimed_original_price,
                "real_savings": claimed_original_price - current_sale_price
            }
            
        # Extract just the prices
        df = pd.DataFrame(price_history)
        df['date'] = pd.to_datetime(df['date'])
        df = df.sort_values('date')
        
        prices_array = df[['price']].values
        
        # Fit IsolationForest to find anomaly spikes in the 60-day history
        df['anomaly'] = self.model.fit_predict(prices_array)
        
        # Filter out anomalous spikes (anomaly = -1) to find the TRUE baseline price
        baseline_prices = df[df['anomaly'] == 1]['price']
        
        # If everything was an anomaly (rare), fallback to median
        if baseline_prices.empty:
            true_baseline_price = df['price'].median()
        else:
            true_baseline_price = baseline_prices.median()
            
        # Logic: If the 'claimed' original price is significantly higher (e.g. 15%+) 
        # than our calculated ML baseline, the brand artificially inflated it.
        is_inflated = claimed_original_price > (true_baseline_price * 1.15)
        
        real_savings = true_baseline_price - current_sale_price
        
        # A sale is only genuine if the sale price is actually lower than the historical baseline
        is_genuine_sale = current_sale_price < true_baseline_price
        
        if is_inflated:
            verdict = "Inflated Price Badge"
            reason = f"Brand claims original price is {claimed_original_price}, but 60-day ML baseline shows it usually sells for {true_baseline_price}."
        elif is_genuine_sale:
            verdict = "Genuine Sale Badge"
            reason = "Discount is authentic compared to 60-day historical baseline."
        else:
            verdict = "No Real Discount"
            reason = "The sale price is the same as the standard historical price."
            
        return {
            "verdict": verdict,
            "reason": reason,
            "claimed_discount": claimed_original_price - current_sale_price,
            "true_original_price": float(true_baseline_price),
            "real_savings": float(real_savings),
            "is_fake_discount": is_inflated
        }

if __name__ == "__main__":
    # Test simulation: 
    # Product usually sells for 4000. For two days before Eid, brand spikes it to 6500.
    # Then announces a "MEGA SALE" at 3500, crossing out 6500 (claiming 3000 discount).
    
    detector = FakeDiscountDetector()
    
    # Generate 58 days of normal 4000 price
    history = [{"date": f"2026-06-{str(i).zfill(2)}", "price": 4000} for i in range(1, 29)]
    history += [{"date": f"2026-07-{str(i).zfill(2)}", "price": 4000} for i in range(1, 29)]
    
    # 2 days of inflated price just before sale
    history += [{"date": "2026-07-30", "price": 6500}, {"date": "2026-07-31", "price": 6500}]
    
    result = detector.detect_fraudulent_discount(
        price_history=history,
        current_sale_price=3500,
        claimed_original_price=6500
    )
    
    import json
    print("Test Results:\n", json.dumps(result, indent=2))
