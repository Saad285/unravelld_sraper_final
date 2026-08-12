import pandas as pd
import numpy as np

def rank_brands_by_value(products_df: pd.DataFrame) -> pd.DataFrame:
    """
    Ranks brands based on their price competitiveness compared to the market average
    for similar product types (e.g., Lawn, Khaddar, Unstitched).
    
    Args:
        products_df: DataFrame with ['brand_id', 'raw_title', 'raw_current_price', 'category_tags']
        
    Returns:
        DataFrame containing brand rankings and price-to-market ratio.
    """
    # Create a copy and clean prices
    df = products_df.copy()
    df = df[df['raw_current_price'] > 0]
    
    # Simple feature extraction for product type (e.g., 'lawn', 'khaddar', 'cambric')
    def extract_fabric(title: str, tags: list) -> str:
        text = str(title).lower() + " " + " ".join(tags).lower()
        if 'lawn' in text: return 'lawn'
        if 'khaddar' in text: return 'khaddar'
        if 'cambric' in text: return 'cambric'
        if 'chiffon' in text: return 'chiffon'
        return 'other'
        
    df['fabric_type'] = df.apply(lambda row: extract_fabric(row['raw_title'], row['category_tags']), axis=1)
    
    # We only rank items where fabric is known (ignore 'other' for accurate comparison)
    analysis_df = df[df['fabric_type'] != 'other']
    
    if analysis_df.empty:
        return pd.DataFrame()
        
    # Calculate market average for each fabric type
    market_avg = analysis_df.groupby('fabric_type')['raw_current_price'].mean().reset_index()
    market_avg.rename(columns={'raw_current_price': 'market_avg_price'}, inplace=True)
    
    # Merge market average back
    analysis_df = analysis_df.merge(market_avg, on='fabric_type')
    
    # Calculate price ratio (Brand Price / Market Average)
    # < 1.0 means cheaper than market (High Value)
    # > 1.0 means more expensive (Premium)
    analysis_df['price_ratio'] = analysis_df['raw_current_price'] / analysis_df['market_avg_price']
    
    # Aggregate by brand
    brand_ranking = analysis_df.groupby('brand_id').agg(
        avg_price_ratio=('price_ratio', 'mean'),
        items_analyzed=('raw_title', 'count')
    ).reset_index()
    
    # Sort from highest value (lowest ratio) to most premium (highest ratio)
    brand_ranking = brand_ranking.sort_values('avg_price_ratio').reset_index(drop=True)
    
    # Assign Tiers
    conditions = [
        (brand_ranking['avg_price_ratio'] <= 0.85),
        (brand_ranking['avg_price_ratio'] <= 1.15),
        (brand_ranking['avg_price_ratio'] > 1.15)
    ]
    tiers = ['High Value (Budget)', 'Standard (Mid-Range)', 'Premium (Luxury)']
    brand_ranking['tier'] = np.select(conditions, tiers, default='Unknown')
    
    return brand_ranking

if __name__ == "__main__":
    # Example usage
    print("Brand Value Ranker initialized. Pass a DataFrame of products to rank_brands_by_value()")
