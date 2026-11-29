#!/usr/bin/env python3
"""Generate diverse property listings with varied affordability across all suburbs.

Produces 7-8 listings per suburb with price variation to cover different buyer budgets.
Output: overwrites data/{region}_listings.json files.

Price bands per listing (relative to suburb median):
  - 2 starter (60-75% of median) — first home buyers
  - 2 mid-range (85-100% of median) — upgraders
  - 2 premium (110-130% of median) — established buyers
  - 1-2 luxury (140-180% of median) — aspirational

Run: python3 data/scripts/generate_listings.py
"""
import json
import random
import os
from pathlib import Path

random.seed(42)  # Reproducible

DATA_DIR = Path(__file__).parent.parent

# --- Region configs ---
REGIONS = {
    "uk": {
        "suburbs_file": "suburbs_uk.json",
        "output_file": "uk_listings.json",
        "currency": "£",
        "median_range": (280000, 650000),
        "types_starter": ["Modern flat", "Terraced house", "Converted flat", "Studio apartment"],
        "types_mid": ["Victorian terrace", "Edwardian semi", "End terrace", "Maisonette"],
        "types_premium": ["Detached house", "Georgian terrace", "Period conversion", "New build house"],
        "types_luxury": ["Detached villa", "Georgian townhouse", "Barn conversion", "Country house"],
        "street_prefixes": ["", "The ", "Old ", "New "],
        "street_names": ["Lane", "Road", "Street", "Avenue", "Close", "Way", "Terrace", "Grove", "Place", "Crescent", "Drive", "Gardens", "Mews", "Court", "Walk"],
        "schools": [
            {"name": "Wellsway School", "type": "secondary"},
            {"name": "St John's Primary", "type": "primary"},
            {"name": "Broadlands Academy", "type": "secondary"},
            {"name": "Redfield Edge Primary", "type": "primary"},
            {"name": "Cotham School", "type": "secondary"},
            {"name": "St Mary's Primary", "type": "primary"},
            {"name": "Fairfield High", "type": "secondary"},
            {"name": "Bishop Road Primary", "type": "primary"},
        ],
        "stations": ["Keynsham", "Bristol Temple Meads", "Clifton Down", "Redland", "Montpelier", "Bedminster", "Parson Street", "Nailsea & Backwell", "Oldfield Park", "Bath Spa"],
    },
    "au": {
        "suburbs_file": "suburbs_au.json",
        "output_file": "au_listings.json",
        "currency": "$",
        "median_range": (750000, 2200000),
        "types_starter": ["Apartment", "Studio", "Unit", "Granny flat"],
        "types_mid": ["Terrace", "Semi-detached", "Townhouse", "Villa"],
        "types_premium": ["Family home", "Edwardian house", "Federation home", "New build"],
        "types_luxury": ["Waterfront home", "Heritage mansion", "Architect-designed", "Penthouse"],
        "street_prefixes": ["", "Old ", "The "],
        "street_names": ["Street", "Road", "Avenue", "Lane", "Parade", "Drive", "Place", "Circuit", "Crescent", "Way", "Close", "Boulevard"],
        "schools": [
            {"name": "Sydney Grammar", "type": "secondary"},
            {"name": "Bondi Beach Public", "type": "primary"},
            {"name": "Melbourne Grammar", "type": "secondary"},
            {"name": "Hawthorn West Primary", "type": "primary"},
            {"name": "Camberwell Grammar", "type": "secondary"},
            {"name": "Coogee Public School", "type": "primary"},
            {"name": "Fort Street High", "type": "secondary"},
            {"name": "Neutral Bay Public", "type": "primary"},
        ],
        "stations": ["Bondi Junction", "Newtown", "Redfern", "Town Hall", "Hawthorn", "Richmond", "Camberwell", "Flinders Street", "Manly Ferry", "Circular Quay"],
    },
    "us": {
        "suburbs_file": "suburbs_us.json",
        "output_file": "us_listings.json",
        "currency": "$",
        "median_range": (350000, 1100000),
        "types_starter": ["Condo", "Townhouse", "Studio condo", "Loft"],
        "types_mid": ["Bungalow", "Ranch house", "Split-level", "Cape Cod"],
        "types_premium": ["Colonial", "Craftsman", "Victorian", "New construction"],
        "types_luxury": ["Estate", "Tudor", "Mid-century modern", "Waterfront"],
        "street_prefixes": ["", "Old ", "East ", "West ", "North ", "South "],
        "street_names": ["Street", "Avenue", "Boulevard", "Drive", "Lane", "Court", "Place", "Way", "Circle", "Trail", "Road"],
        "schools": [
            {"name": "Austin High School", "type": "secondary"},
            {"name": "Barton Hills Elementary", "type": "primary"},
            {"name": "Westlake High", "type": "secondary"},
            {"name": "Mamaroneck High School", "type": "secondary"},
            {"name": "Montclair Kimberley", "type": "secondary"},
            {"name": "Crestview Elementary", "type": "primary"},
            {"name": "Bouldin Creek Elementary", "type": "primary"},
            {"name": "Scarsdale Middle School", "type": "secondary"},
        ],
        "stations": ["Downtown Austin", "MetroRail Crestview", "Penn Station", "Grand Central", "Mamaroneck Station", "Montclair Station", "Hoboken Terminal", "Newark Penn", "Cranford Station", "Bronxville Station"],
    },
    "sg": {
        "suburbs_file": "suburbs_sg.json",
        "output_file": "sg_listings.json",
        "currency": "S$",
        "median_range": (500000, 2500000),
        "types_starter": ["HDB 4-room", "HDB 5-room", "Executive HDB", "Shoebox condo"],
        "types_mid": ["Condo", "Executive condo", "Walk-up apartment", "Cluster house"],
        "types_premium": ["Freehold condo", "Penthouse", "Landed terrace", "Semi-detached"],
        "types_luxury": ["Good Class Bungalow", "Detached house", "Waterfront villa", "Penthouse duplex"],
        "street_prefixes": ["", "Upper ", "Lower "],
        "street_names": ["Road", "Avenue", "Street", "Drive", "Lane", "Place", "Crescent", "Terrace", "Walk", "Close"],
        "schools": [
            {"name": "Raffles Institution", "type": "secondary"},
            {"name": "Nanyang Primary", "type": "primary"},
            {"name": "Anglo-Chinese School", "type": "secondary"},
            {"name": "Henry Park Primary", "type": "primary"},
            {"name": "Hwa Chong Institution", "type": "secondary"},
            {"name": "Ai Tong School", "type": "primary"},
            {"name": "CHIJ St Nicholas", "type": "secondary"},
            {"name": "Rosyth School", "type": "primary"},
        ],
        "stations": ["Orchard MRT", "Bishan MRT", "Ang Mo Kio MRT", "Buona Vista MRT", "Clementi MRT", "Toa Payoh MRT", "Bedok MRT", "Tampines MRT", "Jurong East MRT", "Holland Village MRT"],
    },
    "fr": {
        "suburbs_file": "suburbs_fr.json",
        "output_file": "fr_listings.json",
        "currency": "€",
        "median_range": (300000, 850000),
        "types_starter": ["Studio", "2-pièces", "Chambre de bonne", "Petit appartement"],
        "types_mid": ["3-pièces", "Appartement haussmannien", "Loft", "Duplex"],
        "types_premium": ["4-pièces", "Haussmannien rénové", "Maison de ville", "Penthouse"],
        "types_luxury": ["Hôtel particulier", "Appartement avec terrasse", "Duplex d'exception", "Maison avec jardin"],
        "street_prefixes": ["", "Ancien ", "Nouveau "],
        "street_names": ["Rue", "Avenue", "Boulevard", "Passage", "Impasse", "Place", "Allée", "Cité", "Villa", "Square"],
        "schools": [
            {"name": "Lycée Henri IV", "type": "secondary"},
            {"name": "École Alsacienne", "type": "primary"},
            {"name": "Lycée Louis-le-Grand", "type": "secondary"},
            {"name": "École Bilingue", "type": "primary"},
            {"name": "Lycée Janson de Sailly", "type": "secondary"},
            {"name": "École Montessori", "type": "primary"},
            {"name": "Collège Stanislas", "type": "secondary"},
            {"name": "École Saint-Germain", "type": "primary"},
        ],
        "stations": ["Bastille", "République", "Saint-Lazare", "Nation", "Oberkampf", "Belleville", "Buttes-Chaumont", "Canal Saint-Martin", "Montmartre", "Batignolles"],
    },
    "be": {
        "suburbs_file": "suburbs_be.json", "output_file": "be_listings.json", "currency": "€", "median_range": (220000, 580000),
        "types_starter": ["Appartement", "Studio", "Flat", "Kot rénové"],
        "types_mid": ["Maison de rangée", "Appartement 2ch", "Duplex", "Rez-de-jardin"],
        "types_premium": ["Maison de maître", "Loft", "Penthouse", "Maison 4 façades"],
        "types_luxury": ["Hôtel de maître", "Villa", "Château", "Propriété avec parc"],
        "street_prefixes": ["", "Ancien ", "Nouveau "], "street_names": ["Rue", "Avenue", "Boulevard", "Chaussée", "Place", "Square", "Drève", "Impasse"],
        "schools": [{"name": "Collège Saint-Pierre", "type": "secondary"}, {"name": "École du Parc", "type": "primary"}, {"name": "Atheneum Antwerpen", "type": "secondary"}, {"name": "Sint-Lievenscollege", "type": "secondary"}, {"name": "École Communale", "type": "primary"}, {"name": "Lycée Emile Jacqmain", "type": "secondary"}, {"name": "Heilig-Hartcollege", "type": "secondary"}, {"name": "Basisschool Wilrijk", "type": "primary"}],
        "stations": ["Bruxelles-Central", "Bruxelles-Midi", "Antwerpen-Centraal", "Gent-Sint-Pieters", "Leuven", "Namur", "Mechelen", "Porte de Namur", "Merode", "Schuman"],
    },
    "es": {
        "suburbs_file": "suburbs_es.json", "output_file": "es_listings.json", "currency": "€", "median_range": (195000, 750000),
        "types_starter": ["Estudio", "Piso", "Apartamento", "Ático pequeño"],
        "types_mid": ["Piso 3 hab", "Dúplex", "Bajo con jardín", "Reformado"],
        "types_premium": ["Chalet adosado", "Ático", "Casa unifamiliar", "Piso señorial"],
        "types_luxury": ["Villa", "Finca", "Palacete", "Ático con terraza"],
        "street_prefixes": ["", "Antiguo ", "Nuevo "], "street_names": ["Calle", "Avenida", "Paseo", "Plaza", "Ronda", "Camino", "Travesía", "Carrera"],
        "schools": [{"name": "IES Lope de Vega", "type": "secondary"}, {"name": "CEIP Rufino Blanco", "type": "primary"}, {"name": "Colegio Estudio", "type": "secondary"}, {"name": "Institut Vila de Gràcia", "type": "secondary"}, {"name": "Escola Thau", "type": "secondary"}, {"name": "CEIP Hortaleza", "type": "primary"}, {"name": "Colegio Retamar", "type": "secondary"}, {"name": "Escola Rius i Taulet", "type": "primary"}],
        "stations": ["Sol", "Atocha", "Chamartín", "Passeig de Gràcia", "Sants", "Tribunal", "Bilbao", "Fontana", "Mar de Cristal", "Tres Cantos"],
    },
    "br": {
        "suburbs_file": "suburbs_br.json", "output_file": "br_listings.json", "currency": "R$", "median_range": (450000, 2200000),
        "types_starter": ["Apartamento studio", "Kitnet", "1 quarto", "Flat"],
        "types_mid": ["Apartamento 2q", "Cobertura linear", "Garden", "Sobrado"],
        "types_premium": ["Apartamento 3q", "Cobertura duplex", "Casa em condomínio", "Penthouse"],
        "types_luxury": ["Mansão", "Cobertura triplex", "Casa de praia", "Propriedade"],
        "street_prefixes": ["", "Alto ", "Novo "], "street_names": ["Rua", "Avenida", "Alameda", "Travessa", "Praça", "Largo", "Viela", "Estrada"],
        "schools": [{"name": "Colégio Bandeirantes", "type": "secondary"}, {"name": "Escola Vera Cruz", "type": "primary"}, {"name": "Colégio Santo Agostinho", "type": "secondary"}, {"name": "Escola Parque", "type": "primary"}, {"name": "Colégio Militar", "type": "secondary"}, {"name": "Escola Eleva", "type": "primary"}, {"name": "Graded School", "type": "secondary"}, {"name": "Escola Móbile", "type": "primary"}],
        "stations": ["Faria Lima", "Vila Madalena", "Consolação", "Botafogo", "General Osório", "Moema", "Tatuapé", "Saens Peña", "Brooklin", "Jardim Oceânico"],
    },
    "nl": {
        "suburbs_file": "suburbs_nl.json", "output_file": "nl_listings.json", "currency": "€", "median_range": (320000, 750000),
        "types_starter": ["Appartement", "Bovenwoning", "Benedenwoning", "Studio"],
        "types_mid": ["Tussenwoning", "Hoekwoning", "Maisonnette", "Etagewoning"],
        "types_premium": ["Vrijstaand", "Twee-onder-een-kap", "Herenhuis", "Penthouse"],
        "types_luxury": ["Villa", "Grachtenpand", "Landhuis", "Woonboerderij"],
        "street_prefixes": ["", "Oud ", "Nieuw "], "street_names": ["straat", "laan", "weg", "gracht", "kade", "plein", "singel", "dreef", "pad", "steeg"],
        "schools": [{"name": "Berlage Lyceum", "type": "secondary"}, {"name": "Basisschool De Pijp", "type": "primary"}, {"name": "Montessori Lyceum", "type": "secondary"}, {"name": "International School", "type": "secondary"}, {"name": "Coornhert Lyceum", "type": "secondary"}, {"name": "Utrechts Stedelijk Gymnasium", "type": "secondary"}, {"name": "Basisschool Jordaan", "type": "primary"}, {"name": "De Kraanvogel", "type": "primary"}],
        "stations": ["Amsterdam Centraal", "Amsterdam Zuid", "Utrecht Centraal", "Haarlem", "Leiden", "Rotterdam Centraal", "Den Haag Centraal", "Eindhoven", "Amstel", "Sloterdijk"],
    },
}

TAGS_POOL = {
    "starter": ["Compact", "Low maintenance", "Modern", "Energy efficient", "First home"],
    "mid": ["Garden", "Parking", "Character", "Period features", "Quiet street", "Near station"],
    "premium": ["Garden", "Parking", "Garage", "Schools", "Quiet street", "Views", "Renovated"],
    "luxury": ["Garden", "Garage", "Views", "Pool", "Period features", "Architect-designed", "Gated"],
}

PARKING_OPTIONS = [None, "street", "driveway", "garage", "garage + driveway", "underground"]
NOISE_OPTIONS = ["quiet street", "quiet residential", "moderate", "main road nearby", "very quiet"]
EPC_RATINGS = ["A", "B", "C", "D"]
FLOOD_ZONES = ["none", "none", "none", "zone 1", "zone 2"]
SCHOOL_RATINGS = {
    "uk": ["Outstanding", "Outstanding", "Good", "Good", "Good", "Requires Improvement"],
    "au": ["Excellent", "Excellent", "Good", "Good", "Good", "Average"],
    "us": ["Exemplary", "Exemplary", "Recognized", "Recognized", "Good", "Acceptable"],
    "sg": ["Top", "Top", "Good", "Good", "Good", "Average"],
    "fr": ["Excellent", "Excellent", "Bien", "Bien", "Bien", "Correct"],
    "be": ["Excellent", "Excellent", "Bon", "Bon", "Bon", "Suffisant"],
    "es": ["Excelente", "Excelente", "Bueno", "Bueno", "Bueno", "Aceptable"],
    "br": ["Excelente", "Excelente", "Bom", "Bom", "Bom", "Regular"],
    "nl": ["Excellent", "Excellent", "Goed", "Goed", "Goed", "Voldoende"],
}


def generate_address(suburb: str, region_config: dict) -> str:
    """Generate a plausible street address for a suburb."""
    number = random.randint(1, 120)
    street_name = random.choice(region_config["street_names"])
    # For French, street name goes first
    if "Rue" in region_config["street_names"]:
        word = random.choice(["Voltaire", "Hugo", "Liberté", "Rivoli", "Faubourg", "Temple", "Marais", "Rosiers", "Archives", "Bretagne", "Turenne", "Charonne", "Roquette", "Oberkampf", "Parmentier"])
        return f"{number} {street_name} {word}, {suburb}"
    word = random.choice(["Oak", "Elm", "Church", "Station", "Mill", "Park", "High", "Kings", "Queens", "Victoria", "Albert", "Cambridge", "Oxford", "Bay", "Harbour", "River", "Hill", "Valley", "Meadow", "Forest"])
    return f"{number} {word} {street_name}, {suburb}"


def generate_listings_for_region(region_id: str, region_config: dict) -> list:
    """Generate 7-8 listings per suburb for a region."""
    suburbs_file = DATA_DIR / region_config["suburbs_file"]
    suburbs_data = json.loads(suburbs_file.read_text())

    # Suburbs files are {region_id: [{name, median_price, ...}]}
    suburb_list = suburbs_data.get(region_id, [])
    listings = []
    listing_counter = 1

    for suburb_info in suburb_list:
        suburb = suburb_info["name"]
        # Use the median_price from suburb data if available
        suburb_median = suburb_info.get("median_price")
        if not suburb_median:
            min_median, max_median = region_config["median_range"]
            suburb_hash = hash(suburb) % 100
            suburb_median = min_median + (max_median - min_median) * (suburb_hash / 100)

        # Generate 7-8 listings with varied price bands
        num_listings = random.choice([7, 7, 8, 8])
        bands = [
            ("starter", 0.60, 0.75, region_config["types_starter"]),
            ("starter", 0.65, 0.78, region_config["types_starter"]),
            ("mid", 0.85, 1.00, region_config["types_mid"]),
            ("mid", 0.90, 1.05, region_config["types_mid"]),
            ("premium", 1.10, 1.30, region_config["types_premium"]),
            ("premium", 1.15, 1.35, region_config["types_premium"]),
            ("luxury", 1.40, 1.80, region_config["types_luxury"]),
            ("luxury", 1.50, 2.00, region_config["types_luxury"]),
        ]

        for i in range(num_listings):
            band_name, low_mult, high_mult, types = bands[i]
            price = int(suburb_median * random.uniform(low_mult, high_mult))
            # Round to nearest 1000
            price = round(price / 1000) * 1000

            prop_type = random.choice(types)
            bedrooms = {"starter": random.choice([1, 1, 2, 2]), "mid": random.choice([2, 2, 3, 3]), "premium": random.choice([3, 3, 4, 4]), "luxury": random.choice([4, 4, 5, 5])}[band_name]
            commute = random.randint(5, 50)
            school = random.choice(region_config["schools"])
            station = random.choice(region_config["stations"])
            school_walk = random.randint(5, 20)
            station_walk = random.randint(3, 18)

            tags = random.sample(TAGS_POOL[band_name], min(3, len(TAGS_POOL[band_name])))
            if band_name in ("starter", "mid") and price <= suburb_median:
                tags.insert(0, "Within budget")
            elif band_name in ("premium", "luxury"):
                tags.insert(0, "Above budget")

            garden = {"starter": random.choice([0, 0, 10, 15]), "mid": random.choice([20, 40, 60, 80]), "premium": random.choice([60, 100, 150, 200]), "luxury": random.choice([150, 250, 400, 600])}[band_name]

            listing = {
                "listing_id": f"{region_id.upper()}-{listing_counter:03d}",
                "region": region_id,
                "address": generate_address(suburb, region_config),
                "price": price,
                "type": prop_type,
                "bedrooms": bedrooms,
                "commute_mins": commute,
                "match_score": random.randint(65, 98),
                "tags": tags,
                "school_rating": random.choice(SCHOOL_RATINGS[region_id]),
                "agent_insight": None,  # Populated by agent at runtime
                "nearest_school": {"name": school["name"], "type": school["type"], "walk_mins": school_walk},
                "nearest_station": {"name": station, "walk_mins": station_walk},
                "parking": random.choice(PARKING_OPTIONS),
                "garden_sqm": garden,
                "build_year": random.randint(1880, 2025),
                "broadband_mbps": random.choice([50, 100, 150, 300, 900]),
                "flood_zone": random.choice(FLOOD_ZONES),
                "noise": random.choice(NOISE_OPTIONS),
            }
            # UK-specific: EPC rating
            if region_id == "uk":
                listing["epc_rating"] = random.choice(EPC_RATINGS)
            listings.append(listing)
            listing_counter += 1

    return listings


def main():
    """Generate listings for all regions and write to JSON files."""
    for region_id, region_config in REGIONS.items():
        listings = generate_listings_for_region(region_id, region_config)
        output_file = DATA_DIR / region_config["output_file"]
        output_file.write_text(json.dumps(listings, indent=2))
        # Stats
        prices = [l["price"] for l in listings]
        suburbs = set(l["address"].split(", ")[-1] for l in listings)
        print(f"{region_id}: {len(listings)} listings across {len(suburbs)} suburbs, price range {min(prices):,}-{max(prices):,}")

    print("\nDone. Run './scripts/deploy.sh seed' to push to DynamoDB.")


if __name__ == "__main__":
    main()
