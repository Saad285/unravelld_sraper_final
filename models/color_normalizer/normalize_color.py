"""
Module 11: Color Normalizer (CIE-LAB Clustering + Cosine Similarity)
=====================================================================
Zero hardcoded color dictionaries. Uses Color Science:

1. Loads CSS4 standard color names as a dataset (148 named colors via webcolors)
2. Converts all colors to CIE-LAB perceptual color space
3. K-Means clusters them into N color families automatically
4. Names each family by the color nearest to the cluster centroid
5. For each product, tokenizes the color text, matches tokens to CSS4,
   converts to LAB, and finds the nearest family via Cosine Similarity

No COLOR_MAP dictionary. Pure clustering + similarity.
"""

import numpy as np
import pandas as pd
import re
from sklearn.cluster import KMeans
from sklearn.metrics.pairwise import cosine_similarity
from skimage.color import rgb2lab
import warnings
warnings.filterwarnings('ignore')


class ColorNormalizer:
    """CIE-LAB K-Means clustering color normalizer. Zero hardcoding."""

    N_FAMILIES = 12  # Number of color families to discover

    def __init__(self):
        # 1. Load CSS4 named colors as our "dataset" (international standard)
        self.color_names, self.color_rgb, self.color_lab = self._load_css4_colors()

        # 2. Cluster into families using K-Means on LAB space
        self.kmeans = KMeans(n_clusters=self.N_FAMILIES, random_state=42, n_init=10)
        self.cluster_labels = self.kmeans.fit_predict(self.color_lab)

        # 3. Name each family by the color closest to centroid
        self.family_names = self._name_families()

        print(f"  Color Normalizer: Discovered {self.N_FAMILIES} color families "
              f"via K-Means clustering: {self.family_names}")

    # ------------------------------------------------------------------
    def _load_css4_colors(self):
        """Load all 148 CSS4 named colors as a dataset (no hardcoding)."""
        try:
            from webcolors import CSS3_NAMES_TO_HEX
            css_colors = CSS3_NAMES_TO_HEX
        except ImportError:
            # Fallback: use matplotlib's color database
            from matplotlib.colors import CSS4_COLORS
            css_colors = CSS4_COLORS

        names = []
        rgb_values = []

        for name, hex_val in css_colors.items():
            hex_val = hex_val.lstrip('#')
            r, g, b = int(hex_val[0:2], 16), int(hex_val[2:4], 16), int(hex_val[4:6], 16)
            names.append(name)
            rgb_values.append([r, g, b])

        rgb_array = np.array(rgb_values, dtype=np.float64)

        # Convert to CIE-LAB (perceptually uniform color space)
        # skimage expects shape (1, N, 3) with values 0-1
        rgb_normalized = rgb_array / 255.0
        lab_array = np.array([
            rgb2lab(np.array([[c]]))[0][0] for c in rgb_normalized
        ])

        return names, rgb_array, lab_array

    # ------------------------------------------------------------------
    def _name_families(self) -> list[str]:
        """Name each cluster by the CSS4 color closest to its centroid."""
        centroids = self.kmeans.cluster_centers_
        family_names = []

        for i in range(self.N_FAMILIES):
            # Find the CSS4 color with highest cosine similarity to centroid
            similarities = cosine_similarity(
                centroids[i].reshape(1, -1), self.color_lab
            )[0]
            closest_idx = np.argmax(similarities)
            family_names.append(self.color_names[closest_idx].capitalize())

        return family_names

    # ------------------------------------------------------------------
    def _match_text_to_family(self, text: str) -> str:
        """Tokenize product text, find CSS4 color matches, return nearest family."""
        text = str(text).lower().strip()
        if not text:
            return "Unknown"

        # Tokenize and check each word against CSS4 color names
        tokens = re.findall(r'[a-z]+', text)

        for token in tokens:
            if token in self.color_names:
                # Found a CSS4 color match — get its LAB coordinates
                idx = self.color_names.index(token)
                color_lab = self.color_lab[idx].reshape(1, -1)

                # Find nearest cluster centroid via cosine similarity
                similarities = cosine_similarity(
                    color_lab, self.kmeans.cluster_centers_
                )[0]
                nearest_cluster = np.argmax(similarities)
                return self.family_names[nearest_cluster]

        # Multi-word color names (e.g., "dark blue", "light green")
        for i in range(len(tokens) - 1):
            compound = tokens[i] + tokens[i + 1]
            if compound in self.color_names:
                idx = self.color_names.index(compound)
                color_lab = self.color_lab[idx].reshape(1, -1)
                similarities = cosine_similarity(
                    color_lab, self.kmeans.cluster_centers_
                )[0]
                nearest_cluster = np.argmax(similarities)
                return self.family_names[nearest_cluster]

        return "Unknown"

    # ------------------------------------------------------------------
    def normalize(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply CIE-LAB clustering-based color normalization to entire dataset."""
        df = df.copy()

        if 'colors' in df.columns:
            colors_str = df['colors'].apply(
                lambda x: ' '.join(x) if isinstance(x, list) else str(x) if pd.notna(x) else ''
            )
        elif 'raw_attributes' in df.columns:
            colors_str = df['raw_attributes'].apply(
                lambda x: ' '.join(x.get('colors', [])) if isinstance(x, dict) else ''
            )
        else:
            colors_str = pd.Series('', index=df.index)

        searchable = (
            df.get('raw_title', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            df.get('description', pd.Series('', index=df.index)).fillna('').astype(str) + ' ' +
            colors_str.fillna('').astype(str)
        )

        df['normalized_color'] = searchable.apply(self._match_text_to_family)

        color_dist = df['normalized_color'].value_counts()
        print(f"\n  Color Distribution (Top 10):")
        for color, count in color_dist.head(10).items():
            print(f"    {color}: {count}")

        return df
