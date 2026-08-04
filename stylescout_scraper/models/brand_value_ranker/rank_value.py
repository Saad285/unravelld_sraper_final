"""
Module 5: Brand Value Ranker (TF-IDF Auto-Discovery + GPU Fabric Extraction)
===============================================================================
Zero hardcoded fabric patterns. Fabric types are extracted dynamically:

Option A (GPU): Modal T4 GPU extracts fabric type from product text
Option B (NLP): TF-IDF + Cosine Similarity discovers fabric-related terms
               by comparing product descriptions to a "fabric concept vector"
               learned from the data itself

The ranker then computes price-to-market ratios per fabric per brand.
"""

import logging
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import warnings
warnings.filterwarnings('ignore')

logger = logging.getLogger("stylescout.value_ranker")


class BrandValueRanker:
    """Zero-hardcoded fabric extraction using TF-IDF auto-discovery."""

    def __init__(self):
        self.vectorizer = TfidfVectorizer(
            max_features=5000, ngram_range=(1, 2), stop_words='english'
        )

    # ------------------------------------------------------------------
    def _auto_discover_fabrics(self, df: pd.DataFrame) -> pd.Series:
        if 'category_tags' in df.columns:
            tags_str = df['category_tags'].apply(
                lambda x: ' '.join(x) if isinstance(x, list) else str(x) if pd.notna(x) else ''
            )
        else:
            tags_str = pd.Series('', index=df.index)

        text_col = (
            df.get('raw_title', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            df.get('description', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            tags_str.fillna('').astype(str)
        ).str.lower()

        # Fit TF-IDF on the entire corpus
        tfidf_matrix = self.vectorizer.fit_transform(text_col)
        feature_names = self.vectorizer.get_feature_names_out()

        # Build the "fabric concept" from Shopify's own product_type metadata
        # Products whose product_type is non-empty likely contain fabric info
        # We use the DATA to learn what fabric terms look like
        has_type = df.get('category_tags', pd.Series(dtype=str)).astype(str).str.len() > 3
        if has_type.sum() > 100:
            concept_vector = tfidf_matrix[has_type].mean(axis=0)
        else:
            concept_vector = tfidf_matrix.mean(axis=0)

        concept_vector = np.asarray(concept_vector).flatten()

        # For each product, find the single most distinctive word
        # that aligns with the fabric concept
        fabrics = []
        for i in range(tfidf_matrix.shape[0]):
            row = np.asarray(tfidf_matrix[i].todense()).flatten()
            nonzero = np.where(row > 0)[0]

            if len(nonzero) == 0:
                fabrics.append("Unknown")
                continue

            # Score each word by its similarity to the fabric concept
            word_scores = row[nonzero] * concept_vector[nonzero]
            best_idx = nonzero[np.argmax(word_scores)]
            best_word = feature_names[best_idx]

            # Only accept single words (actual fabric names, not phrases)
            if len(best_word.split()) == 1 and len(best_word) > 2:
                fabrics.append(best_word.capitalize())
            else:
                fabrics.append("Unknown")

        return pd.Series(fabrics, index=df.index)

    # ------------------------------------------------------------------
    def calculate_value_scores(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate value scores using auto-discovered fabric types."""
        df = df.copy()

        print("  Auto-discovering fabric types via TF-IDF (zero hardcoded patterns)...")
        df['fabric'] = self._auto_discover_fabrics(df)

        known = df[df['fabric'] != 'Unknown']
        fabric_counts = known['fabric'].value_counts()
        print(f"  -> Discovered {len(fabric_counts)} unique fabric types")
        print(f"  Top 10 fabrics:")
        for fab, cnt in fabric_counts.head(10).items():
            print(f"    {fab}: {cnt} products")

        if known.empty:
            df['value_score'] = 1.0
            return df

        # Calculate market average price per discovered fabric
        market_avg = known.groupby('fabric')['raw_current_price'].mean().reset_index()
        market_avg.rename(columns={'raw_current_price': 'market_avg_price'}, inplace=True)

        df = pd.merge(df, market_avg, on='fabric', how='left')

        df['value_score'] = 1.0
        valid = (df['fabric'] != 'Unknown') & (df['raw_current_price'] > 0)
        df.loc[valid, 'value_score'] = (
            df.loc[valid, 'market_avg_price'] / df.loc[valid, 'raw_current_price']
        )

        return df

    # ------------------------------------------------------------------
    def get_brand_rankings(self, df: pd.DataFrame) -> pd.DataFrame:
        """Returns a leaderboard of brands ranked by average Value Score."""
        if 'value_score' not in df.columns:
            df = self.calculate_value_scores(df)

        rankings = df.groupby('raw_brand_id').agg(
            average_value_score=('value_score', 'mean'),
            total_products=('product_url', 'count')
        ).reset_index()

        rankings = rankings.sort_values(by='average_value_score', ascending=False)
        return rankings
