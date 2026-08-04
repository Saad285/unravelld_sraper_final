import json
import os
from pathlib import Path

CONFIGS_DIR = Path(__file__).parent / "brands"
CONFIGS_DIR.mkdir(parents=True, exist_ok=True)

def write_json(filename, data):
    with open(CONFIGS_DIR / filename, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def main():
    # Template
    template = {
        "_comment_usage": "Copy this file and rename to your_brand.json. Fill in the fields below.",
        "brand_id": "your_brand_snake_case",
        "brand_name": "Your Brand Display Name",
        "engine_type": "shopify | static | playwright",
        "base_url": "https://example.com",
        "enabled": True,
        "rate_limit_seconds": 1.0,
        "pagination": { "max_pages": 20, "page_size": 250 },
        "categories": [],
        "selectors": {},
        "playwright_options": {},
        "extra": {}
    }
    write_json("_template.json", template)

    # Helper for shopify categories
    def build_shopify_cats(demos_str):
        cats = []
        demos = [d.strip() for d in demos_str.split(",")]
        for demo in demos:
            if demo == "Women":
                cats.append({"demographic": "Women", "tags": ["women", "ladies"]})
            elif demo == "Men":
                cats.append({"demographic": "Men", "tags": ["men", "gents"]})
            elif demo == "Kids":
                cats.append({"demographic": "Kids", "tags": ["kids", "boys", "girls"]})
        return cats

    shopify_brands = [
        ("junaid_jamshed", "Junaid Jamshed", "https://www.junaidjamshed.com", "Men, Women, Kids", {}),
        ("alkaram", "Alkaram Studio", "https://www.alkaramstudio.com", "Men, Women, Kids", {}),
        ("gulahmed", "Gul Ahmed", "https://www.gulahmedshop.com", "Men, Women, Kids", {}),
        ("nishat", "Nishat Linen", "https://nishatlinen.com", "Men, Women, Kids", {}),
        ("sana_safinaz", "Sana Safinaz", "https://www.sanasafinaz.com", "Women", {}),
        ("mariab", "Maria.B", "https://www.mariab.pk", "Women, Kids", {}),
        ("bonanza", "Bonanza Satrangi", "https://bonanzasatrangi.com", "Men, Women, Kids", {}),
        ("generation", "Generation", "https://generation.com.pk", "Women", {}),
        ("ethnic", "Ethnic by Outfitters", "https://ethnic.pk", "Women", {}),
        ("limelight", "Limelight", "https://www.limelight.pk", "Women", {}),
        ("beechtree", "Beechtree", "https://beechtree.pk", "Women", {}),
        ("cross_stitch", "Cross Stitch", "https://www.crossstitch.pk", "Women", {}),
        ("ego", "Ego", "https://wearego.com", "Women", {}),
        ("so_kamal", "So Kamal", "https://www.sokamal.com", "Women", {}),
        ("kayseria", "Kayseria", "https://www.kayseria.com", "Women", {}),
        ("zellbury", "Zellbury", "https://zellbury.com", "Women", {}),
        ("edenrobe", "Edenrobe", "https://edenrobe.com", "Men, Women, Kids", {}),
        ("orient", "Orient Textiles", "https://shopatorient.com", "Women", {"needs_alt_url": True}),
        ("kross_kulture", "Kross Kulture", "https://krosskulture.com", "Women", {}),
        ("mauve", "Mauve", "https://mauveoriginals.com", "Women", {}),
        ("morbagh", "MorBagh", "https://morbagh.pk", "Women", {"needs_alt_url": True}),
        ("saya", "Saya", "https://saya.pk", "Women", {}),
        ("oaks", "Oaks", "https://oaks.pk", "Women", {}),
        ("carmin", "Carmin", "https://carmin.pk", "Women", {}),
        ("outfitters", "Outfitters", "https://outfitters.com.pk", "Men, Women", {}),
        ("breakout", "Breakout", "https://breakout.com.pk", "Men, Women", {}),
        ("charcoal", "Charcoal", "https://charcoal.com.pk", "Men", {}),
        ("diners", "Diners", "https://diners.com.pk", "Men, Women, Kids", {}),
        ("cambridge", "Cambridge", "https://thecambridgeshop.com", "Men", {}),
        ("uniworth", "Uniworth", "https://uniworthshop.com", "Men", {}),
        ("lawrencepur", "Lawrencepur", "https://lawrencepur.com", "Men", {}),
        ("royal_tag", "Royal Tag", "https://royaltag.com.pk", "Men", {}),
        ("monark", "Monark", "https://monark.com.pk", "Men", {}),
        ("cougar", "Cougar", "https://cougar.com.pk", "Men", {"needs_alt_url": True}),
        ("leisure_club", "Leisure Club", "https://leisureclub.pk", "Men, Women, Kids", {}),
        ("furor", "Furor", "https://furorjeans.com", "Men", {}),
        ("minnie_minors", "Minnie Minors", "https://minnieminors.com", "Kids", {}),
        ("bachaa_party", "Bachaa Party", "https://bachaaparty.com", "Kids", {}),
        ("rollover", "Rollover", "https://rollover.com.pk", "Kids", {}),
        ("cocobee", "Cocobee", "https://cocobee.com.pk", "Kids", {}),
        ("zubaidas", "Zubaidas Online", "https://zubaidasonline.com", "Kids", {}),
        ("baby_planet", "Baby Planet", "https://babyplanet.pk", "Kids", {}),
        ("mytogso", "MyTogso", "https://mytogso.com", "Kids", {}),
        ("branny", "Branny", "https://branny.pk", "Kids", {}),
        ("asim_jofa", "Asim Jofa", "https://asimjofa.com", "Women", {}),
        ("mushq", "Mushq", "https://mushq.pk", "Women", {}),
        ("zainab_chottani", "Zainab Chottani", "https://zainabchottani.com", "Women", {}),
        ("hussain_rehar", "Hussain Rehar", "https://hussainrehar.com", "Women", {}),
        ("sobia_nazir", "Sobia Nazir", "https://sobianazir.net", "Women", {}),
    ]

    for b_id, b_name, b_url, demos, extra in shopify_brands:
        data = {
            "brand_id": b_id,
            "brand_name": b_name,
            "engine_type": "shopify",
            "base_url": b_url,
            "enabled": True,
            "rate_limit_seconds": 1.0,
            "pagination": {"max_pages": 20, "page_size": 250},
            "categories": build_shopify_cats(demos),
            "extra": extra
        }
        write_json(f"{b_id}.json", data)

    # Pepperland (shopify but disabled)
    write_json("pepperland.json", {
        "brand_id": "pepperland",
        "brand_name": "Pepperland",
        "engine_type": "shopify",
        "base_url": "https://pepperland.pk",
        "enabled": False,
        "rate_limit_seconds": 1.0,
        "pagination": {"max_pages": 20, "page_size": 250},
        "categories": build_shopify_cats("Kids"),
        "extra": {"note": "redirects to beechtree.pk"}
    })

    # Static brands
    khaadi = {
        "brand_id": "khaadi",
        "brand_name": "Khaadi",
        "engine_type": "static",
        "base_url": "https://khaadi.com",
        "enabled": True,
        "rate_limit_seconds": 2.0,
        "pagination": {"max_pages": 20, "page_size": 250},
        "categories": [
            {"url": "https://khaadi.com/woman", "demographic": "Women"},
            {"url": "https://khaadi.com/man", "demographic": "Men"},
            {"url": "https://khaadi.com/kids", "demographic": "Kids"},
            {"url": "https://khaadi.com/sale", "demographic": "Women", "tags": ["sale"]}
        ],
        "selectors": {
            "product_card": ".product-tile, .product-item",
            "title": "a.link::text, .product-item-link::text",
            "price": ".value.cc-price::text, .price-sales .value::text, .price::text",
            "original_price": ".price-standard .value::text, .old-price::text",
            "image": "img.tile-image::attr(src), img.product-image::attr(src)",
            "link": "a.link::attr(href), a[href*='/p/']::attr(href)",
            "next_page": ".pagination .next a::attr(href)"
        },
        "extra": {}
    }
    write_json("khaadi.json", khaadi)

    bareeze = {
        "brand_id": "bareeze",
        "brand_name": "Bareeze",
        "engine_type": "static",
        "base_url": "https://www.bareeze.com",
        "enabled": True,
        "rate_limit_seconds": 2.0,
        "pagination": {"max_pages": 20, "page_size": 250},
        "categories": [
            {"url": "https://www.bareeze.com/women", "demographic": "Women"}
        ],
        "selectors": {
            "product_card": ".product-item, .product-tile",
            "title": ".product-item-link::text, .product-name a::text",
            "price": ".price-wrapper .price::text, .special-price .price::text",
            "original_price": ".old-price .price::text",
            "image": ".product-image-photo::attr(src)",
            "link": ".product-item-link::attr(href), .product-name a::attr(href)",
            "next_page": ".pages-item-next a::attr(href)"
        },
        "extra": {}
    }
    write_json("bareeze.json", bareeze)

    # Playwright brands
    sapphire = {
        "brand_id": "sapphire",
        "brand_name": "Sapphire",
        "engine_type": "playwright",
        "base_url": "https://pk.sapphireonline.pk",
        "enabled": True,
        "rate_limit_seconds": 3.0,
        "pagination": {"max_pages": 20, "page_size": 250},
        "categories": [
            {"url": "https://pk.sapphireonline.pk/collections/unstitched", "demographic": "Women", "tags": ["unstitched"]},
            {"url": "https://pk.sapphireonline.pk/collections/pret", "demographic": "Women", "tags": ["pret"]},
            {"url": "https://pk.sapphireonline.pk/collections/sale", "demographic": "Women", "tags": ["sale"]},
            {"url": "https://pk.sapphireonline.pk/collections/new-arrivals", "demographic": "Women", "tags": ["new-arrivals"]},
            {"url": "https://pk.sapphireonline.pk/collections/man", "demographic": "Men", "tags": ["man"]}
        ],
        "selectors": {
            "product_card": ".product-tile, .product-card, .grid__item, [data-product-id], article.product",
            "title": "h2, h3, .product-title, .card__heading",
            "price": ".price, .product-price, .money, .value.cc-price",
            "original_price": ".price-standard, .compare-at-price",
            "image": "img.tile-image::attr(src), img::attr(src)",
            "link": "a.link::attr(href), a::attr(href)"
        },
        "playwright_options": {
            "scroll_count": 8,
            "scroll_delay_ms": 800,
            "wait_for_selector": ".product-tile, .product-card",
            "intercept_patterns": ["Search-Show", "ProductSearch", "search"]
        },
        "extra": {}
    }
    write_json("sapphire.json", sapphire)

    hopscotch = {
        "brand_id": "hopscotch",
        "brand_name": "Hopscotch",
        "engine_type": "playwright",
        "base_url": "https://hopscotch.pk",
        "enabled": True,
        "rate_limit_seconds": 3.0,
        "pagination": {"max_pages": 20, "page_size": 250},
        "categories": [
            {"url": "https://hopscotch.pk/collections/boys", "demographic": "Kids", "tags": ["boys"]},
            {"url": "https://hopscotch.pk/collections/girls", "demographic": "Kids", "tags": ["girls"]},
            {"url": "https://hopscotch.pk/collections/infants", "demographic": "Kids", "tags": ["infants"]}
        ],
        "selectors": {
            "product_card": ".product-card, .product-item, .grid__item, article",
            "title": "h2, h3, h4, .product-title, .product-name",
            "price": ".price, .product-price, .sale-price",
            "original_price": ".original-price, .compare-price, .old-price",
            "image": "img::attr(src), img::attr(data-src)",
            "link": "a::attr(href)"
        },
        "playwright_options": {
            "scroll_count": 10,
            "scroll_delay_ms": 1000,
            "wait_for_selector": ".product-card, .product-item",
            "intercept_patterns": ["products", "search", "catalog"]
        },
        "extra": {}
    }
    write_json("hopscotch.json", hopscotch)

    # Unreachable
    unreachable = [
        ("image_store", "Image", "https://imageestore.com", "Women", {"status": "unreachable", "reason": "connection_refused"}),
        ("rang_ja", "Rang Ja", "https://rangja.com.pk", "Women", {"status": "unreachable", "reason": "connection_refused"}),
        ("warda", "Warda", "https://www.warda.com.pk", "Women", {"status": "unreachable", "reason": "connection_refused"})
    ]

    for b_id, b_name, b_url, demos, extra in unreachable:
        data = {
            "brand_id": b_id,
            "brand_name": b_name,
            "engine_type": "shopify", # arbitrary, won't run
            "base_url": b_url,
            "enabled": False,
            "rate_limit_seconds": 1.0,
            "pagination": {"max_pages": 20, "page_size": 250},
            "categories": build_shopify_cats(demos),
            "extra": extra
        }
        write_json(f"{b_id}.json", data)

    print("All configs generated successfully.")

if __name__ == "__main__":
    main()
