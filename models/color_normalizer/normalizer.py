import cv2
import numpy as np
from sklearn.cluster import KMeans
from collections import Counter
import warnings
import webcolors
from skimage import color as skcolor

# Suppress KMeans warning on Windows
warnings.filterwarnings("ignore", category=UserWarning)

class ColorNormalizer:
    """Normalize colors from both textual descriptions and image data.

    * **Textual normalization** – builds colour families on‑the‑fly by clustering
      the full CSS3 colour palette (≈140 names). The number of families is
      configurable (default = 12, mirroring the list in the original proposal).
    * **Image based extraction** – uses K‑Means to find the dominant colour in an
      image and returns it as a HEX code.

    This replaces the previous hard‑coded ``self.color_families`` mapping with a
    mathematically‑driven approach while keeping the public API unchanged.
    """

    def __init__(self, n_families: int = 12):
        """Initialise the normaliser.

        Args:
            n_families: Desired number of colour families. The default of 12
                corresponds to the classic groups (red, blue, green, …, black).
        """
        self.n_families = n_families
        self._build_color_families()

    # ---------------------------------------------------------------------
    # 1️⃣  Build colour families from the CSS3 colour list – a mathematically
    #     driven alternative to the hard‑coded dictionary.
    # ---------------------------------------------------------------------
    def _build_color_families(self) -> None:
        """Cluster the full CSS3 colour palette into ``n_families`` groups.

        The steps are:
        1. Pull the 140+ colour names and their HEX values via ``webcolors``.
        2. Convert HEX → RGB → CIE‑LAB (perceptually uniform colour space).
        3. Run ``KMeans`` on the LAB vectors.
        4. Store a mapping ``variant → family_name`` where the family name is the
           most representative colour (the cluster centre converted back to a
           CSS name).
        """
        # 1️⃣ Gather CSS3 colour names and HEX codes
        css_names = list(webcolors.CSS3_NAMES_TO_HEX.keys())
        hex_codes = [webcolors.CSS3_NAMES_TO_HEX[name] for name in css_names]

        # 2️⃣ Convert HEX → RGB (0‑255) → LAB (0‑100, -128‑127, -128‑127)
        rgb = np.array([list(int(h[i:i+2], 16) for i in (1, 3, 5)) for h in hex_codes], dtype=np.float32)
        lab = skcolor.rgb2lab(rgb / 255.0)  # skimage expects 0‑1 range

        # 3️⃣ K‑Means clustering in LAB space
        kmeans = KMeans(n_clusters=self.n_families, random_state=42, n_init=10)
        kmeans.fit(lab)
        labels = kmeans.labels_

        # 4️⃣ Determine a readable family name for each cluster
        centroids = kmeans.cluster_centers_
        family_names = []
        for centroid in centroids:
            dists = np.linalg.norm(lab - centroid, axis=1)
            nearest_idx = np.argmin(dists)
            family_names.append(css_names[nearest_idx])

        # 5️⃣ Build reverse lookup: variant → family_name (lower‑cased)
        self.variant_to_family: dict[str, str] = {}
        for variant, label in zip(css_names, labels):
            family = family_names[label]
            self.variant_to_family[variant.lower()] = family.lower()

    # ---------------------------------------------------------------------
    # 2️⃣  Textual colour normalisation – maps any raw colour string to one of the generated families.
    # ---------------------------------------------------------------------
    def normalize_text_color(self, raw_color: str) -> str:
        """Map an arbitrary colour description to one of the generated families.

        The function performs a *substring* search over the variant dictionary.
        If a known variant appears anywhere in the input (case‑insensitive),
        the associated family is returned.  If nothing matches, ``"unknown"`` is
        returned.
        """
        if not raw_color:
            return "unknown"
        text = raw_color.lower()
        for variant, family in self.variant_to_family.items():
            if variant in text:
                return family
        return "unknown"

    # ---------------------------------------------------------------------
    # 3️⃣  Image based dominant colour extraction (unchanged from the original).
    # ---------------------------------------------------------------------
    def extract_dominant_color_hex(self, image_path: str, k: int = 3) -> str | None:
        """Return the HEX code of the most dominant colour in *image_path*.

        The image is resized for speed, background pixels are filtered out, and
        K‑Means (default = 3 clusters) is applied. The centre of the largest
        cluster is translated to ``#RRGGBB``.
        """
        try:
            img = cv2.imread(image_path)
            if img is None:
                return None
            img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            img = cv2.resize(img, (100, 100), interpolation=cv2.INTER_AREA)
            pixels = img.reshape(-1, 3)
            # Filter out near‑white / near‑black background pixels
            mask = np.all(pixels > [10, 10, 10], axis=1) & np.all(pixels < [245, 245, 245], axis=1)
            filtered = pixels[mask] if np.any(mask) else pixels
            if len(filtered) < 10:
                filtered = pixels
            kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
            kmeans.fit(filtered)
            counts = Counter(kmeans.labels_)
            dominant_cluster = counts.most_common(1)[0][0]
            dominant_rgb = kmeans.cluster_centers_[dominant_cluster]
            return '#{:02x}{:02x}{:02x}'.format(int(dominant_rgb[0]), int(dominant_rgb[1]), int(dominant_rgb[2]))
        except Exception:
            return None

    # ---------------------------------------------------------------------
    # 4️⃣  Helper for debugging – prints the generated families.
    # ---------------------------------------------------------------------
    def print_families(self) -> None:
        """Utility to show the mapping of a few sample variants.
        Useful when integrating the normaliser into the pipeline.
        """
        print("Generated colour families (sample):")
        shown = set()
        for variant, family in list(self.variant_to_family.items())[:20]:
            if family not in shown:
                print(f"  {family} <- {variant}")
                shown.add(family)

if __name__ == '__main__':
    # Quick sanity check – generate families and normalise a few examples
    normalizer = ColorNormalizer()
    normalizer.print_families()
    examples = ["Midnight Wine", "Sapphire Blue", "Olive Green", "Burnt Orange", "Jet Black"]
    for ex in examples:
        print(f"'{ex}' → {normalizer.normalize_text_color(ex)}")
