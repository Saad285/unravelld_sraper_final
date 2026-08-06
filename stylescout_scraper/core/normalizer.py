import re
import numpy as np
import webcolors
import colour
from typing import List
import matplotlib.colors as mc

from .schema import NormalizedAttributes, NormalizedColor

# ==============================================================================
# MAPPING DICTIONARIES
# ==============================================================================

COLOR_MAP = {
    "Green": ["mint", "olive", "sea green", "emerald", "lime", "pista", "forest green", "bottle green", "sage"],
    "Red": ["crimson", "maroon", "ruby", "scarlet", "cherry", "brick", "blood red", "burgundy", "wine"],
    "Blue": ["navy", "teal", "aqua", "cyan", "indigo", "sky blue", "sapphire", "cobalt", "turquoise"],
    "Pink": ["fuchsia", "rose", "peach", "magenta", "salmon", "blush", "hot pink", "coral", "tea pink"],
    "Yellow": ["mustard", "lemon", "amber", "gold", "canary"],
    "Purple": ["plum", "lavender", "violet", "lilac", "mauve", "eggplant"],
    "Neutral": ["beige", "camel", "sand", "ivory", "taupe", "khaki", "nude", "fawn", "cream", "off white", "off-white", "almond"],
    "Black": ["charcoal", "obsidian", "jet black", "ink", "black"],
    "White": ["snow", "pearl", "chalk", "milky", "white"],
    "Grey": ["silver", "ash", "slate", "graphite", "steel", "grey", "gray"],
    "Brown": ["chocolate", "coffee", "mocha", "rust", "copper", "tan", "chestnut", "brown"],
    "Orange": ["tangerine", "burnt orange", "apricot", "carrot", "orange"]
}

FAMILY_HEX = {
    "Green": "#008000",
    "Red": "#FF0000",
    "Blue": "#0000FF",
    "Pink": "#FFC0CB",
    "Yellow": "#FFFF00",
    "Purple": "#800080",
    "Neutral": "#F5F5DC",
    "Black": "#000000",
    "White": "#FFFFFF",
    "Grey": "#808080",
    "Brown": "#A52A2A",
    "Orange": "#FFA500"
}

SHADE_HEX = {
    "mint": "#3EB489", "pista": "#93C572", "olive": "#808000", "sea green": "#2E8B57", "emerald": "#50C878",
    "crimson": "#DC143C", "maroon": "#800000", "ruby": "#E0115F",
    "navy": "#000080", "teal": "#008080", "aqua": "#00FFFF", "cyan": "#00FFFF", "indigo": "#4B0082", "sky blue": "#87CEEB",
    "fuchsia": "#FF00FF", "rose": "#FF007F", "peach": "#FFE5B4", "magenta": "#FF00FF", "salmon": "#FA8072",
    "mustard": "#FFDB58", "lemon": "#FFF700", "amber": "#FFBF00", "gold": "#FFD700",
    "plum": "#DDA0DD", "lavender": "#E6E6FA", "lilac": "#C8A2C8", "mauve": "#E0B0FF",
    "beige": "#F5F5DC", "camel": "#C19A6B", "ivory": "#FFFFF0", "taupe": "#483C32", "khaki": "#C3B091", "nude": "#F2E8DA", "fawn": "#E5AA70", "almond": "#EED9C4",
    "charcoal": "#36454F", "obsidian": "#0B1215",
    "silver": "#C0C0C0", "ash": "#B2BEB5", "slate": "#708090",
    "chocolate": "#D2691E", "coffee": "#6F4E37", "mocha": "#493D26", "rust": "#B7410E", "copper": "#B87333", "tan": "#D2B48C"
}

SIZE_MAP = {
    "S": ["small", "sm", "size 1", "36"],
    "M": ["medium", "med", "size 2", "38"],
    "L": ["large", "lrg", "size 3", "40"],
    "XL": ["extra large", "x-large", "size 4", "42"],
    "XS": ["extra small", "x-small", "size 0", "34"],
    "XXL": ["double extra large", "xx-large", "2xl", "size 5", "44"]
}

DEMOGRAPHIC_MAP = {
    "Women": ["ladies", "woman", "women", "womens", "women's", "female", "girls", "girl", "unstitched", "pret"],
    "Men": ["men", "man", "mens", "men's", "male", "boys", "boy"],
    "Kids": ["kids", "infant", "toddler", "children", "baby", "junior"]
}

FABRIC_KEYWORDS = [
    "lawn", "cotton", "chiffon", "silk", "khaddar", "viscose", "velvet", 
    "linen", "georgette", "cambric", "organza", "net", "jacquard", "karandi", "slub",
    "denim", "fleece", "wool"
]

OCCASION_KEYWORDS = {
    "Festive": ["festive", "wedding", "embroidery", "embroidered", "zari", "sequin", "formal", "party", "heavy"],
    "Casual": ["casual", "daily wear", "printed", "digital print", "basic", "everyday"]
}

APPAREL_KEYWORDS = {
    "Kurta": ["kurta", "kurti", "shirt", "kameez", "tunic", "top"],
    "Trousers": ["trousers", "pants", "shalwar", "salwar", "leggings", "pajama", "culottes", "bottoms", "denim", "jeans"],
    "Dupatta": ["dupatta", "shawl", "stole", "scarf", "chadar"],
    "Suit": ["suit", "co-ord", "set", "ensemble"],
    "Footwear": ["shoes", "khussa", "flats", "heels", "sandals", "slippers", "pumps", "sneakers"],
    "Accessories": ["bag", "jewelry", "necklace", "earrings", "clutch", "purse", "perfume", "fragrance"]
}


# Pre-compute LAB for families for fast Delta-E mathematical distance
FAMILY_LAB = {}
for family, hex_val in FAMILY_HEX.items():
    rgb = np.array(webcolors.hex_to_rgb(hex_val)) / 255.0
    xyz = colour.sRGB_to_XYZ(rgb)
    lab = colour.XYZ_to_Lab(xyz)
    FAMILY_LAB[family] = lab


# Brand-Specific Vocabulary Mapping (e.g. Alkaram RTW -> Ready to Wear)
BRAND_VOCABULARY_MAP = {
    "alkaram": {"rtw": "ready to wear", "unstitched": "unstitched"},
    "khaadi": {"pret": "ready to wear", "khas": "premium", "unstitched": "unstitched"},
    "sana_safinaz": {"ready to wear": "ready to wear", "muzlin": "lawn", "mahnoor": "luxury"},
    "j.": {"kurti": "kurta", "stitched": "ready to wear", "cast": "premium"},
    "sapphire": {"ready to wear": "ready to wear", "unstitched": "unstitched", "pop": "casual"},
    "gulahmed": {"ideas pret": "ready to wear", "unstitched": "unstitched", "festive": "wedding"},
    "edenrobe": {"ready to wear": "ready to wear", "unstitched": "unstitched", "premium": "premium"},
    "outfitters": {"tops": "shirt", "bottoms": "trousers", "tees": "casual shirt"},
    "ethnic": {"pret": "ready to wear", "unstitched": "unstitched", "rozana": "casual"},
}

class ProductNormalizer:
    """NLP-lite engine to normalize raw scraped fields into standardized FYP clusters."""

    @classmethod
    def process(
        cls, 
        brand_id: str,
        title: str, 
        description: str, 
        raw_colors: List[str], 
        raw_sizes: List[str], 
        raw_demographic: str, 
        raw_tags: List[str]
    ) -> NormalizedAttributes:
        """Run the normalization pipeline on the extracted data."""
        
        # Lowercase everything for easier searching
        search_corpus = f"{title} {description} {' '.join(raw_tags)}".lower()

        # Translate brand-specific jargon using the Map
        b_id = brand_id.lower().strip() if brand_id else ""
        if b_id in BRAND_VOCABULARY_MAP:
            for jargon, translation in BRAND_VOCABULARY_MAP[b_id].items():
                # Replace exact words
                search_corpus = re.sub(rf'\b{jargon}\b', translation, search_corpus)

        # 1. Colors
        normalized_colors = []
        for raw_c in raw_colors:
            raw_c_low = raw_c.lower().strip()
            found = False
            for base_color, shades in COLOR_MAP.items():
                if raw_c_low == base_color.lower() or any(shade in raw_c_low for shade in shades):
                    
                    # Determine hex code
                    hex_code = FAMILY_HEX.get(base_color, "#000000") # Default to family
                    for shade in shades:
                        if shade in raw_c_low and shade in SHADE_HEX:
                            hex_code = SHADE_HEX[shade]
                            break
                    
                    normalized_colors.append(NormalizedColor(
                        exact=raw_c.strip(),
                        family=base_color,
                        hex_code=hex_code
                    ))
                    found = True
                    break
            if not found:
                # ADVANCED: Mathematical LAB Distance Clustering
                try:
                    # Attempt to get hex if it's a standard web color or XKCD color
                    fallback_hex = None
                    try:
                        fallback_hex = webcolors.name_to_hex(raw_c_low)
                    except ValueError:
                        xkcd_key = f"xkcd:{raw_c_low}"
                        if xkcd_key in mc.XKCD_COLORS:
                            fallback_hex = mc.XKCD_COLORS[xkcd_key].upper()
                        else:
                            raise ValueError(f"Color {raw_c_low} not found in webcolors or XKCD")
                    
                    rgb = np.array(webcolors.hex_to_rgb(fallback_hex)) / 255.0
                    xyz = colour.sRGB_to_XYZ(rgb)
                    lab = colour.XYZ_to_Lab(xyz)
                    
                    # Find closest family using CIEDE2000 Delta-E Mathematical distance
                    closest_family = "Unknown"
                    min_dist = float('inf')
                    for family, f_lab in FAMILY_LAB.items():
                        dist = colour.delta_E(lab, f_lab, method="CIE 2000")
                        if dist < min_dist:
                            min_dist = dist
                            closest_family = family
                    
                    normalized_colors.append(NormalizedColor(
                        exact=raw_c.strip(),
                        family=closest_family,
                        hex_code=fallback_hex
                    ))
                except ValueError:
                    # Not a known color string to webcolors, fallback
                    normalized_colors.append(NormalizedColor(
                        exact=raw_c.strip(),
                        family="Unknown",
                        hex_code="#000000"
                    ))

        # 2. Sizes
        normalized_sizes = set()
        for raw_s in raw_sizes:
            raw_s_low = raw_s.lower().strip()
            found = False
            for base_size, synonyms in SIZE_MAP.items():
                if raw_s_low == base_size.lower() or raw_s_low in synonyms:
                    normalized_sizes.add(base_size)
                    found = True
                    break
            if not found:
                normalized_sizes.add(raw_s.upper().strip())

        # 3. Demographics
        normalized_demographics = set()
        demo_tokens = [raw_demographic.lower()] + [t.lower() for t in raw_tags]
        for token in demo_tokens:
            for demo_key, keywords in DEMOGRAPHIC_MAP.items():
                if token in keywords or any(kw in token for kw in keywords):
                    normalized_demographics.add(demo_key)

        # 4. Piece Count
        piece_count = 1
        if re.search(r'\b3[-\s]?p(c|iece)\b', search_corpus):
            piece_count = 3
        elif re.search(r'\b2[-\s]?p(c|iece)\b', search_corpus):
            piece_count = 2

        # 5. Fabric Types
        fabrics = set()
        for fabric in FABRIC_KEYWORDS:
            if re.search(rf'\b{fabric}\b', search_corpus):
                fabrics.add(fabric.capitalize())

        # 6. Apparel Type
        apparel_type = ""
        for apparel, keywords in APPAREL_KEYWORDS.items():
            if any(re.search(rf'\b{kw}\b', search_corpus) for kw in keywords):
                apparel_type = apparel
                break # Just pick the first dominant one

        # 7. Occasions
        occasions = set()
        for occasion_key, keywords in OCCASION_KEYWORDS.items():
            if any(re.search(rf'\b{kw}\b', search_corpus) for kw in keywords):
                occasions.add(occasion_key)

        # 8. Pattern Type
        patterns = set()
        if re.search(r'\b(floral|flower)\b', search_corpus):
            patterns.add("Floral")
        if re.search(r'\b(geometric|abstract)\b', search_corpus):
            patterns.add("Geometric")
        if re.search(r'\b(solid|plain)\b', search_corpus):
            patterns.add("Solid")

        # Cleanup defaults
        if not normalized_demographics:
            # Fallback to scanning the corpus if tags/demo field failed
            for demo_key, keywords in DEMOGRAPHIC_MAP.items():
                if any(re.search(rf'\b{kw}\b', search_corpus) for kw in keywords):
                    normalized_demographics.add(demo_key)
            if not normalized_demographics:
                normalized_demographics.add("Women") # Safest fallback in PK fashion

        if not apparel_type:
            apparel_type = "Uncategorized"

        # 9. Dynamic ML Classification for VTON (Strictly NO Hardcoding)
        # Pre-VTON Heuristic Gatekeeper: Most efficient check for multi-piece and unstitched edge cases
        if "unstitched" in search_corpus or "fabric" in search_corpus:
            vton_category = "Not Supported (Unstitched)"
        elif piece_count > 1:
            vton_category = "Full Body" # Automatically resolves the 2-piece suit confusion
        else:
            # DO NOT run heavy HuggingFace Transformers (BART) inside the mass scraper loop!
            # It causes a 1.6GB download per product and massive memory leaks.
            # The VTON module will classify this at runtime if a user clicks Try-On.
            vton_category = "Pending ML Classification"

        return NormalizedAttributes(
            colors=normalized_colors,
            sizes=sorted(list(normalized_sizes)),
            demographics=sorted(list(normalized_demographics)),
            fabric_types=sorted(list(fabrics)),
            piece_count=piece_count,
            apparel_type=apparel_type,
            vton_category=vton_category,
            occasions=sorted(list(occasions)),
            pattern_type=sorted(list(patterns))
        )
