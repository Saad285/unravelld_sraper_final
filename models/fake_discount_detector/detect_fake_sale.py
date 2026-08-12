"""
Module 4: Fake Discount Detector
Uses IsolationForest (Unsupervised Learning) to identify fake discounts across the scraped dataset.
"""

import pandas as pd
from sklearn.ensemble import IsolationForest
import numpy as np

class FakeDiscountDetector:
    def __init__(self, contamination=0.05):
        # We assume 5% of all discounts are artificially inflated (Fake)
        self.model = IsolationForest(contamination=contamination, random_state=42)
        self.is_trained = False

    def fit_predict(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Takes a dataframe of products, calculates discount percentages, 
        and flags anomalies (Fake Discounts) using Isolation Forest.
        """
        # Ensure we are not mutating the original dataframe
        df = df.copy()
        
        # Calculate discount percentage
        # Handle division by zero and nulls
        df['discount_pct'] = 0.0
        sale_mask = (df['raw_original_price'] > 0) & (df['raw_current_price'] < df['raw_original_price'])
        
        df.loc[sale_mask, 'discount_pct'] = (
            (df.loc[sale_mask, 'raw_original_price'] - df.loc[sale_mask, 'raw_current_price']) 
            / df.loc[sale_mask, 'raw_original_price']
        ) * 100

        # Features for anomaly detection: Discount Percentage and Current Price
        # We only train on products that are actually on sale
        X_sales = df.loc[sale_mask, ['discount_pct', 'raw_current_price']].fillna(0)
        
        df['is_fake_discount'] = False
        
        if len(X_sales) > 50: # Need enough data points to detect anomalies
            preds = self.model.fit_predict(X_sales)
            
            # IsolationForest returns -1 for anomalies, 1 for normal data points
            # An anomaly with a massive discount_pct but normal market current_price is a fake discount
            anomaly_mask = (preds == -1)
            
            # Map back to the main dataframe
            # We filter anomalies that have unusually high discounts compared to the norm
            df.loc[sale_mask, 'is_fake_discount'] = anomaly_mask
            
        return df

if __name__ == "__main__":
    # Test script
    print("Testing Fake Discount Detector Initialization...")
    detector = FakeDiscountDetector()
    print("IsolationForest ready for Anomaly Detection.")
