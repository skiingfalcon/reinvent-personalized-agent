#!/usr/bin/env python3
"""Generate realistic 3-month transaction data for Sarah Mitchell.
Aligned with TrueLayer AIS transaction schema (Open Banking PSD2).
Covers Mar-May 2026 with recurring patterns that drive life profile inference."""
import json
import random
import boto3
from datetime import date, timedelta
from pathlib import Path

import os
REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-southeast-2")
TABLE = "housing-ecosystem-transactions"

# Sarah: 28, young professional, dog owner, gym member, 3-day commuter, cafe lover, saving for deposit
# Income: £58k (£4,833/mo net), Rent: £1,100, Savings: £800/mo

def generate_sarah():
    txns = []

    for month_offset in range(3):
        m = 3 + month_offset  # Mar, Apr, May 2026
        base = date(2026, m, 1)

        # === INCOME ===
        txns.append({"date": f"2026-{m:02d}-28", "amount": 4833.33, "category": "salary", "merchant": "MERIDIAN CONSULTING", "recurring": True, "description": "Monthly salary", "transaction_type": "CREDIT"})

        # === FIXED COSTS (recurring) ===
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1100.00, "category": "rent", "merchant": "BRISTOL LETTINGS LTD", "recurring": True, "description": "Monthly rent DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -39.99, "category": "fitness", "merchant": "PURE GYM", "recurring": True, "description": "Gym membership DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -65.00, "category": "insurance", "merchant": "AVIVA LIFE INSURANCE", "recurring": True, "description": "Life insurance DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -42.00, "category": "subscription", "merchant": "VODAFONE UK", "recurring": True, "description": "Mobile phone DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -13.99, "category": "subscription", "merchant": "NETFLIX.COM", "recurring": True, "description": "Streaming subscription", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -9.99, "category": "subscription", "merchant": "SPOTIFY UK", "recurring": True, "description": "Music subscription", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-08", "amount": -120.00, "category": "utilities", "merchant": "OCTOPUS ENERGY", "recurring": True, "description": "Energy DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-08", "amount": -35.00, "category": "utilities", "merchant": "BRISTOL WATER", "recurring": True, "description": "Water DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -28.00, "category": "insurance", "merchant": "ADMIRAL CAR INSURANCE", "recurring": True, "description": "Car insurance DD", "transaction_type": "DEBIT"})

        # === SAVINGS TRANSFER ===
        txns.append({"date": f"2026-{m:02d}-02", "amount": -800.00, "category": "savings_transfer", "merchant": "MARCUS SAVINGS", "recurring": True, "description": "Standing order to savings", "transaction_type": "DEBIT"})

        # === TRANSPORT (3-day commuter pattern: Mon/Tue/Thu) ===
        commute_days = []
        d = base
        while d.month == m:
            if d.weekday() in (0, 1, 3):  # Mon, Tue, Thu
                commute_days.append(d)
            d += timedelta(days=1)
        for cd in commute_days[:12]:  # ~12 commute days per month
            txns.append({"date": cd.isoformat(), "amount": -5.20, "category": "transport", "merchant": "GWR TRAIN TICKET", "recurring": False, "description": "Bristol TM to Bath Spa", "transaction_type": "DEBIT"})

        # === PETS (dog owner signals) ===
        txns.append({"date": f"2026-{m:02d}-04", "amount": -45.00, "category": "pets", "merchant": "PETS AT HOME", "recurring": False, "description": "Dog food and treats", "transaction_type": "DEBIT"})
        if month_offset == 1:  # Vet visit in April
            txns.append({"date": f"2026-{m:02d}-15", "amount": -85.00, "category": "pets", "merchant": "VETS4PETS BRISTOL", "recurring": False, "description": "Annual vaccination", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-18", "amount": -28.50, "category": "pets", "merchant": "PETS AT HOME", "recurring": False, "description": "Dog toys and accessories", "transaction_type": "DEBIT"})

        # === CAFE (weekend pattern) ===
        txns.append({"date": f"2026-{m:02d}-06", "amount": -4.50, "category": "cafe", "merchant": "COSTA COFFEE TEMPLE MEADS", "recurring": False, "description": "Latte", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-07", "amount": -8.20, "category": "cafe", "merchant": "HART BAKERY BRISTOL", "recurring": False, "description": "Brunch", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-13", "amount": -5.80, "category": "cafe", "merchant": "SMALL STREET ESPRESSO", "recurring": False, "description": "Flat white + pastry", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -12.50, "category": "cafe", "merchant": "THE BRISTOLIAN CAFE", "recurring": False, "description": "Weekend brunch for 2", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-20", "amount": -4.80, "category": "cafe", "merchant": "COSTA COFFEE TEMPLE MEADS", "recurring": False, "description": "Cappuccino", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-21", "amount": -6.90, "category": "cafe", "merchant": "PINKMANS BAKERY", "recurring": False, "description": "Sourdough + coffee", "transaction_type": "DEBIT"})

        # === GROCERIES ===
        txns.append({"date": f"2026-{m:02d}-03", "amount": -62.40, "category": "groceries", "merchant": "SAINSBURYS BRISTOL", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -55.80, "category": "groceries", "merchant": "SAINSBURYS BRISTOL", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-17", "amount": -71.20, "category": "groceries", "merchant": "SAINSBURYS BRISTOL", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-24", "amount": -48.90, "category": "groceries", "merchant": "ALDI BEDMINSTER", "recurring": False, "description": "Top-up shop", "transaction_type": "DEBIT"})

        # === DINING / SOCIAL ===
        txns.append({"date": f"2026-{m:02d}-09", "amount": -38.50, "category": "dining", "merchant": "PASTA LOCO BRISTOL", "recurring": False, "description": "Dinner for 2", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-16", "amount": -24.00, "category": "dining", "merchant": "PIEMINISTER STOKES CROFT", "recurring": False, "description": "Lunch with friend", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-23", "amount": -52.00, "category": "dining", "merchant": "THE OX BRISTOL", "recurring": False, "description": "Birthday dinner", "transaction_type": "DEBIT"})

        # === LEISURE ===
        txns.append({"date": f"2026-{m:02d}-11", "amount": -15.00, "category": "leisure", "merchant": "WATERSHED CINEMA", "recurring": False, "description": "Film tickets x2", "transaction_type": "DEBIT"})
        if month_offset == 0:
            txns.append({"date": f"2026-{m:02d}-22", "amount": -45.00, "category": "leisure", "merchant": "BRISTOL OLD VIC", "recurring": False, "description": "Theatre tickets", "transaction_type": "DEBIT"})

        # === FITNESS (beyond gym - park run, yoga) ===
        txns.append({"date": f"2026-{m:02d}-12", "amount": -12.00, "category": "fitness", "merchant": "YOGA WEST BRISTOL", "recurring": False, "description": "Drop-in class", "transaction_type": "DEBIT"})

        # === PROPERTY PORTAL (property browsing signal) ===
        if month_offset >= 1:
            txns.append({"date": f"2026-{m:02d}-19", "amount": -0.00, "category": "property_search", "merchant": "PROPERTY PORTAL APP", "recurring": False, "description": "Property alert subscription", "transaction_type": "DEBIT"})

    # Sort by date descending (most recent first)
    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_tom():
    """Tom: 42, homeowner, remortgaging, established, drives to work, pub regular, DIY."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        txns.append({"date": f"2026-{m:02d}-25", "amount": 6250.00, "category": "salary", "merchant": "WESTFIELD ENGINEERING", "recurring": True, "description": "Monthly salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1450.00, "category": "mortgage", "merchant": "NATIONWIDE MORTGAGE", "recurring": True, "description": "Mortgage DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -145.00, "category": "utilities", "merchant": "BRITISH GAS", "recurring": True, "description": "Energy DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -42.00, "category": "utilities", "merchant": "WESSEX WATER", "recurring": True, "description": "Water DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -85.00, "category": "insurance", "merchant": "DIRECT LINE HOME INS", "recurring": True, "description": "Home insurance DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -55.00, "category": "insurance", "merchant": "ADMIRAL CAR INSURANCE", "recurring": True, "description": "Car insurance DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -500.00, "category": "savings_transfer", "merchant": "VANGUARD ISA", "recurring": True, "description": "ISA contribution", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -48.00, "category": "subscription", "merchant": "SKY TV", "recurring": True, "description": "TV package DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -11.99, "category": "subscription", "merchant": "AMAZON PRIME", "recurring": True, "description": "Prime membership", "transaction_type": "DEBIT"})

        # Transport (drives, fuel + car wash)
        for week in range(4):
            txns.append({"date": (base + timedelta(days=week*7+2)).isoformat(), "amount": -65.00, "category": "transport", "merchant": "SHELL KEYNSHAM", "recurring": False, "description": "Fuel", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": -8.00, "category": "transport", "merchant": "IMO CAR WASH", "recurring": False, "description": "Car wash", "transaction_type": "DEBIT"})

        # Groceries (family shop, bigger baskets)
        txns.append({"date": f"2026-{m:02d}-04", "amount": -95.40, "category": "groceries", "merchant": "WAITROSE KEYNSHAM", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-11", "amount": -88.20, "category": "groceries", "merchant": "WAITROSE KEYNSHAM", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-18", "amount": -102.50, "category": "groceries", "merchant": "WAITROSE KEYNSHAM", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-25", "amount": -78.90, "category": "groceries", "merchant": "TESCO BATH ROAD", "recurring": False, "description": "Top-up shop", "transaction_type": "DEBIT"})

        # DIY / Home improvement
        txns.append({"date": f"2026-{m:02d}-08", "amount": -45.00, "category": "home", "merchant": "B&Q LONGWELL GREEN", "recurring": False, "description": "Garden supplies", "transaction_type": "DEBIT"})
        if month_offset == 1:
            txns.append({"date": f"2026-{m:02d}-20", "amount": -220.00, "category": "home", "merchant": "SCREWFIX DIRECT", "recurring": False, "description": "Bathroom fittings", "transaction_type": "DEBIT"})

        # Pub / social
        txns.append({"date": f"2026-{m:02d}-07", "amount": -32.00, "category": "nightlife", "merchant": "THE LOCK KEEPER KEYNSHAM", "recurring": False, "description": "Friday drinks", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -28.50, "category": "nightlife", "merchant": "THE TALBOT KEYNSHAM", "recurring": False, "description": "Pub lunch", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-21", "amount": -35.00, "category": "nightlife", "merchant": "THE LOCK KEEPER KEYNSHAM", "recurring": False, "description": "Saturday evening", "transaction_type": "DEBIT"})

        # Dining
        txns.append({"date": f"2026-{m:02d}-12", "amount": -65.00, "category": "dining", "merchant": "THE PUMP ROOM BATH", "recurring": False, "description": "Anniversary dinner", "transaction_type": "DEBIT"})

    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_james_priya():
    """James & Priya: 35, couple, one self-employed, school-age child, second home buyers."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        # Dual income
        txns.append({"date": f"2026-{m:02d}-25", "amount": 5200.00, "category": "salary", "merchant": "AVONDALE HEALTH GROUP", "recurring": True, "description": "Priya salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": 3800.00, "category": "salary", "merchant": "PATEL DESIGN STUDIO", "recurring": True, "description": "James self-employed draw", "transaction_type": "CREDIT"})

        # Mortgage (existing home)
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1680.00, "category": "mortgage", "merchant": "HSBC MORTGAGE", "recurring": True, "description": "Mortgage DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -1200.00, "category": "savings_transfer", "merchant": "NATIONWIDE SAVINGS", "recurring": True, "description": "Deposit savings SO", "transaction_type": "DEBIT"})

        # Childcare (school-age child signal)
        txns.append({"date": f"2026-{m:02d}-01", "amount": -450.00, "category": "childcare", "merchant": "LITTLE STARS AFTER SCHOOL", "recurring": True, "description": "After school club", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -35.00, "category": "childcare", "merchant": "SWIMMING LESSONS BRISTOL", "recurring": True, "description": "Weekly swimming", "transaction_type": "DEBIT"})

        # Family groceries
        txns.append({"date": f"2026-{m:02d}-03", "amount": -110.00, "category": "groceries", "merchant": "SAINSBURYS EMERSONS GREEN", "recurring": False, "description": "Family weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -95.00, "category": "groceries", "merchant": "SAINSBURYS EMERSONS GREEN", "recurring": False, "description": "Family weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-17", "amount": -125.00, "category": "groceries", "merchant": "OCADO DELIVERY", "recurring": False, "description": "Online delivery", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-24", "amount": -88.00, "category": "groceries", "merchant": "ALDI FISHPONDS", "recurring": False, "description": "Top-up shop", "transaction_type": "DEBIT"})

        # Transport (Priya drives, James cycles)
        txns.append({"date": f"2026-{m:02d}-05", "amount": -55.00, "category": "transport", "merchant": "BP FISHPONDS", "recurring": False, "description": "Fuel", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-19", "amount": -55.00, "category": "transport", "merchant": "BP FISHPONDS", "recurring": False, "description": "Fuel", "transaction_type": "DEBIT"})

        # Family activities
        txns.append({"date": f"2026-{m:02d}-07", "amount": -28.00, "category": "leisure", "merchant": "BRISTOL ZOO PROJECT", "recurring": False, "description": "Family day out", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -18.00, "category": "leisure", "merchant": "WE THE CURIOUS", "recurring": False, "description": "Science museum", "transaction_type": "DEBIT"})

        # Cafe (family brunches)
        txns.append({"date": f"2026-{m:02d}-08", "amount": -22.00, "category": "cafe", "merchant": "THE GARDEN CAFE BRISTOL", "recurring": False, "description": "Family brunch", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": -18.50, "category": "cafe", "merchant": "BOSTON TEA PARTY", "recurring": False, "description": "Coffee and cake", "transaction_type": "DEBIT"})

        # Subscriptions
        txns.append({"date": f"2026-{m:02d}-04", "amount": -15.99, "category": "subscription", "merchant": "DISNEY PLUS", "recurring": True, "description": "Streaming", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -7.99, "category": "subscription", "merchant": "APPLE ICLOUD", "recurring": True, "description": "Storage", "transaction_type": "DEBIT"})

        # Utilities
        txns.append({"date": f"2026-{m:02d}-06", "amount": -155.00, "category": "utilities", "merchant": "EDF ENERGY", "recurring": True, "description": "Energy DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -38.00, "category": "utilities", "merchant": "BRISTOL WATER", "recurring": True, "description": "Water DD", "transaction_type": "DEBIT"})

    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_emma():
    """Emma: 24, renting, early career, not ready yet, nightlife, building deposit slowly."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        txns.append({"date": f"2026-{m:02d}-28", "amount": 2850.00, "category": "salary", "merchant": "BRIGHTPATH FINANCIAL", "recurring": True, "description": "Monthly salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -750.00, "category": "rent", "merchant": "OPENRENT BRISTOL", "recurring": True, "description": "Room rent DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -200.00, "category": "savings_transfer", "merchant": "MONZO SAVINGS POT", "recurring": True, "description": "Deposit savings", "transaction_type": "DEBIT"})

        # Subscriptions
        txns.append({"date": f"2026-{m:02d}-03", "amount": -35.00, "category": "subscription", "merchant": "THREE MOBILE", "recurring": True, "description": "Phone DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -10.99, "category": "subscription", "merchant": "SPOTIFY PREMIUM", "recurring": True, "description": "Music", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -7.99, "category": "subscription", "merchant": "NETFLIX.COM", "recurring": True, "description": "Streaming", "transaction_type": "DEBIT"})

        # Transport (bus, occasional Uber)
        txns.append({"date": f"2026-{m:02d}-05", "amount": -72.00, "category": "transport", "merchant": "FIRST BUS MONTHLY", "recurring": True, "description": "Bus pass", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-09", "amount": -12.50, "category": "transport", "merchant": "UBER UK", "recurring": False, "description": "Late night home", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-16", "amount": -8.50, "category": "transport", "merchant": "UBER UK", "recurring": False, "description": "To friend's house", "transaction_type": "DEBIT"})

        # Nightlife (strong signal)
        txns.append({"date": f"2026-{m:02d}-07", "amount": -45.00, "category": "nightlife", "merchant": "THEKLA BRISTOL", "recurring": False, "description": "Friday night out", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-08", "amount": -28.00, "category": "nightlife", "merchant": "THE LANES BRISTOL", "recurring": False, "description": "Bowling + drinks", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -52.00, "category": "nightlife", "merchant": "MOTION BRISTOL", "recurring": False, "description": "Club night", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-21", "amount": -38.00, "category": "nightlife", "merchant": "KING STREET BREW HOUSE", "recurring": False, "description": "Saturday drinks", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-22", "amount": -15.00, "category": "nightlife", "merchant": "DELIVEROO", "recurring": False, "description": "Late night food", "transaction_type": "DEBIT"})

        # Cafe
        txns.append({"date": f"2026-{m:02d}-06", "amount": -4.20, "category": "cafe", "merchant": "PRET A MANGER", "recurring": False, "description": "Morning coffee", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-13", "amount": -5.50, "category": "cafe", "merchant": "FULL COURT PRESS", "recurring": False, "description": "Flat white", "transaction_type": "DEBIT"})

        # Groceries (smaller, shared house)
        txns.append({"date": f"2026-{m:02d}-04", "amount": -35.00, "category": "groceries", "merchant": "LIDL BEDMINSTER", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-11", "amount": -28.00, "category": "groceries", "merchant": "LIDL BEDMINSTER", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-18", "amount": -32.00, "category": "groceries", "merchant": "ALDI BEDMINSTER", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-25", "amount": -22.00, "category": "groceries", "merchant": "TESCO EXPRESS", "recurring": False, "description": "Quick bits", "transaction_type": "DEBIT"})

        # Fitness (cheap, occasional)
        txns.append({"date": f"2026-{m:02d}-10", "amount": -25.00, "category": "fitness", "merchant": "THE GYM GROUP", "recurring": True, "description": "Gym membership", "transaction_type": "DEBIT"})

        # Dining
        txns.append({"date": f"2026-{m:02d}-12", "amount": -18.00, "category": "dining", "merchant": "NANDOS CABOT CIRCUS", "recurring": False, "description": "Lunch with mates", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-19", "amount": -22.00, "category": "dining", "merchant": "WAGAMAMA BRISTOL", "recurring": False, "description": "Dinner", "transaction_type": "DEBIT"})

    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_liam():
    """Liam: 30, tech worker, Sydney, first-time buyer, surfer, coffee snob, saving aggressively."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        txns.append({"date": f"2026-{m:02d}-15", "amount": 7916.67, "category": "salary", "merchant": "CANVA PTY LTD", "recurring": True, "description": "Monthly salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -2400.00, "category": "rent", "merchant": "RAY WHITE BONDI", "recurring": True, "description": "Rent DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -1500.00, "category": "savings_transfer", "merchant": "ING SAVINGS MAXIMISER", "recurring": True, "description": "Deposit savings", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -59.99, "category": "fitness", "merchant": "FITNESS FIRST BONDI", "recurring": True, "description": "Gym membership", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -65.00, "category": "subscription", "merchant": "TELSTRA MOBILE", "recurring": True, "description": "Phone plan", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -16.99, "category": "subscription", "merchant": "STAN ENTERTAINMENT", "recurring": True, "description": "Streaming", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -180.00, "category": "utilities", "merchant": "ORIGIN ENERGY", "recurring": True, "description": "Energy DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -45.00, "category": "utilities", "merchant": "SYDNEY WATER", "recurring": True, "description": "Water DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -95.00, "category": "insurance", "merchant": "NRMA INSURANCE", "recurring": True, "description": "Car insurance", "transaction_type": "DEBIT"})

        # Transport (train commuter, 4 days/week)
        commute_days = [d for d in (base + timedelta(days=i) for i in range(28)) if d.month == m and d.weekday() in (0, 1, 2, 3)]
        for cd in commute_days[:16]:
            txns.append({"date": cd.isoformat(), "amount": -4.80, "category": "transport", "merchant": "OPAL CARD TOP UP", "recurring": False, "description": "Train to CBD", "transaction_type": "DEBIT"})

        # Coffee (daily, specialty)
        txns.append({"date": f"2026-{m:02d}-03", "amount": -5.50, "category": "cafe", "merchant": "SINGLE O SURRY HILLS", "recurring": False, "description": "Long black", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -6.00, "category": "cafe", "merchant": "MECCA COFFEE", "recurring": False, "description": "Flat white", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-07", "amount": -5.50, "category": "cafe", "merchant": "CAMPOS COFFEE NEWTOWN", "recurring": False, "description": "Batch brew", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -12.00, "category": "cafe", "merchant": "BILLS BONDI", "recurring": False, "description": "Brunch", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -5.50, "category": "cafe", "merchant": "SINGLE O SURRY HILLS", "recurring": False, "description": "Long black", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-17", "amount": -18.00, "category": "cafe", "merchant": "THE GROUNDS ALEXANDRIA", "recurring": False, "description": "Weekend brunch", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-21", "amount": -5.50, "category": "cafe", "merchant": "MECCA COFFEE", "recurring": False, "description": "Flat white", "transaction_type": "DEBIT"})

        # Surf (lifestyle signal)
        txns.append({"date": f"2026-{m:02d}-08", "amount": -35.00, "category": "leisure", "merchant": "LET'S GO SURFING BONDI", "recurring": False, "description": "Board hire", "transaction_type": "DEBIT"})
        if month_offset == 1:
            txns.append({"date": f"2026-{m:02d}-20", "amount": -180.00, "category": "leisure", "merchant": "SURF DIVE N SKI", "recurring": False, "description": "Wetsuit", "transaction_type": "DEBIT"})

        # Groceries
        txns.append({"date": f"2026-{m:02d}-04", "amount": -85.00, "category": "groceries", "merchant": "WOOLWORTHS BONDI JUNCTION", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-11", "amount": -72.00, "category": "groceries", "merchant": "WOOLWORTHS BONDI JUNCTION", "recurring": False, "description": "Weekly shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-18", "amount": -95.00, "category": "groceries", "merchant": "HARRIS FARM MARKETS", "recurring": False, "description": "Fresh produce", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-25", "amount": -65.00, "category": "groceries", "merchant": "ALDI BONDI JUNCTION", "recurring": False, "description": "Top-up", "transaction_type": "DEBIT"})

        # Dining
        txns.append({"date": f"2026-{m:02d}-09", "amount": -55.00, "category": "dining", "merchant": "ICEBERGS DINING BONDI", "recurring": False, "description": "Dinner", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-16", "amount": -32.00, "category": "dining", "merchant": "THAI POTHONG NEWTOWN", "recurring": False, "description": "Dinner with mates", "transaction_type": "DEBIT"})

        # FHSS contribution
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1250.00, "category": "savings_transfer", "merchant": "AUSTRALIAN SUPER FHSS", "recurring": True, "description": "First Home Super Saver", "transaction_type": "DEBIT"})

    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_mei():
    """Mei: 34, couple upgrading, Melbourne, one child, both working, looking for more space."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        # Dual income
        txns.append({"date": f"2026-{m:02d}-15", "amount": 6800.00, "category": "salary", "merchant": "ANZ BANKING GROUP", "recurring": True, "description": "Mei salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-28", "amount": 5200.00, "category": "salary", "merchant": "ZHANG ARCHITECTURE", "recurring": True, "description": "Wei self-employed", "transaction_type": "CREDIT"})

        # Existing mortgage
        txns.append({"date": f"2026-{m:02d}-01", "amount": -2800.00, "category": "mortgage", "merchant": "CBA HOME LOAN", "recurring": True, "description": "Home loan DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -2000.00, "category": "savings_transfer", "merchant": "WESTPAC SAVINGS", "recurring": True, "description": "Upgrade deposit fund", "transaction_type": "DEBIT"})

        # Childcare
        txns.append({"date": f"2026-{m:02d}-01", "amount": -580.00, "category": "childcare", "merchant": "GUARDIAN CHILDCARE RICHMOND", "recurring": True, "description": "Childcare fees", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -45.00, "category": "childcare", "merchant": "LITTLE KICKERS HAWTHORN", "recurring": True, "description": "Soccer class", "transaction_type": "DEBIT"})

        # Groceries
        txns.append({"date": f"2026-{m:02d}-03", "amount": -145.00, "category": "groceries", "merchant": "COLES HAWTHORN", "recurring": False, "description": "Family shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-10", "amount": -120.00, "category": "groceries", "merchant": "COLES HAWTHORN", "recurring": False, "description": "Family shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-17", "amount": -135.00, "category": "groceries", "merchant": "WOOLWORTHS CAMBERWELL", "recurring": False, "description": "Family shop", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-24", "amount": -98.00, "category": "groceries", "merchant": "ALDI HAWTHORN", "recurring": False, "description": "Top-up", "transaction_type": "DEBIT"})

        # Transport (drives)
        txns.append({"date": f"2026-{m:02d}-06", "amount": -75.00, "category": "transport", "merchant": "BP HAWTHORN", "recurring": False, "description": "Fuel", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-20", "amount": -75.00, "category": "transport", "merchant": "BP HAWTHORN", "recurring": False, "description": "Fuel", "transaction_type": "DEBIT"})

        # Cafe
        txns.append({"date": f"2026-{m:02d}-07", "amount": -14.00, "category": "cafe", "merchant": "LUNE CROISSANTERIE", "recurring": False, "description": "Family pastries", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-14", "amount": -22.00, "category": "cafe", "merchant": "PROUD MARY COLLINGWOOD", "recurring": False, "description": "Brunch", "transaction_type": "DEBIT"})

        # Family activities
        txns.append({"date": f"2026-{m:02d}-08", "amount": -35.00, "category": "leisure", "merchant": "MELBOURNE ZOO", "recurring": False, "description": "Family day", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": -28.00, "category": "leisure", "merchant": "SCIENCEWORKS", "recurring": False, "description": "Kids museum", "transaction_type": "DEBIT"})

        # Utilities + insurance
        txns.append({"date": f"2026-{m:02d}-05", "amount": -195.00, "category": "utilities", "merchant": "AGL ENERGY", "recurring": True, "description": "Energy DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -55.00, "category": "utilities", "merchant": "YARRA VALLEY WATER", "recurring": True, "description": "Water DD", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -120.00, "category": "insurance", "merchant": "ALLIANZ HOME INSURANCE", "recurring": True, "description": "Home + contents", "transaction_type": "DEBIT"})

        # Subscriptions
        txns.append({"date": f"2026-{m:02d}-04", "amount": -22.99, "category": "subscription", "merchant": "BINGE STREAMING", "recurring": True, "description": "Streaming", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -55.00, "category": "subscription", "merchant": "OPTUS MOBILE", "recurring": True, "description": "Phone plan", "transaction_type": "DEBIT"})

    txns.sort(key=lambda t: t["date"], reverse=True)
    return txns


def generate_marcus():
    """Marcus: 29, software engineer, Austin TX, first-time buyer, active, saving aggressively."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        txns.append({"date": f"2026-{m:02d}-01", "amount": 5208.33, "category": "salary", "merchant": "DATASTREAM LABS INC", "recurring": True, "description": "Bi-weekly salary 1", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": 5208.33, "category": "salary", "merchant": "DATASTREAM LABS INC", "recurring": True, "description": "Bi-weekly salary 2", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1850.00, "category": "rent", "merchant": "GREYSTAR PROPERTIES", "recurring": True, "description": "Rent ACH", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -3200.00, "category": "savings_transfer", "merchant": "ALLY BANK SAVINGS", "recurring": True, "description": "Savings transfer", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -79.99, "category": "fitness", "merchant": "EQUINOX AUSTIN", "recurring": True, "description": "Gym membership", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -45.00, "category": "subscription", "merchant": "T-MOBILE", "recurring": True, "description": "Phone plan", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -15.99, "category": "subscription", "merchant": "SPOTIFY PREMIUM", "recurring": True, "description": "Music", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -130.00, "category": "utilities", "merchant": "AUSTIN ENERGY", "recurring": True, "description": "Electric", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -50.00, "category": "utilities", "merchant": "AT&T FIBER", "recurring": True, "description": "Internet", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -145.00, "category": "insurance", "merchant": "GEICO AUTO", "recurring": True, "description": "Car insurance", "transaction_type": "DEBIT"})

        # Cafe/coffee (Austin coffee culture)
        for d in range(1, 28, 2):
            if date(2026, m, d).weekday() < 6:
                txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-5.50 - (d % 3), 2), "category": "cafe", "merchant": random.choice(["HOUNDSTOOTH COFFEE", "FLEET COFFEE", "FIGURE 8 COFFEE", "CENOTE CAFE"]), "recurring": False, "description": "Coffee", "transaction_type": "DEBIT"})

        # Fitness/outdoor (running, cycling)
        for d in [3, 7, 10, 14, 17, 21, 24, 28]:
            if d <= 28:
                txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-12 - (d % 5), 2), "category": "fitness", "merchant": random.choice(["REI CO-OP AUSTIN", "ROGUE RUNNING", "BICYCLE SPORT SHOP"]), "recurring": False, "description": "Outdoor gear/activity", "transaction_type": "DEBIT"})

        # Food/dining
        for d in [5, 8, 12, 15, 19, 22, 26]:
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-25 - (d % 10), 2), "category": "dining", "merchant": random.choice(["TORCHYS TACOS", "FRANKLIN BBQ", "UCHI AUSTIN", "RAMEN TATSU-YA", "VERACRUZ ALL NATURAL"]), "recurring": False, "description": "Dining out", "transaction_type": "DEBIT"})

        # Gas (drives to work)
        for d in [4, 11, 18, 25]:
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": -48.00, "category": "transport", "merchant": "HEB FUEL STATION", "recurring": False, "description": "Gas", "transaction_type": "DEBIT"})

    return txns


def generate_rachel():
    """Rachel & Mike: 36, Brooklyn upgraders, dual income, child, saving for suburbs."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)

        txns.append({"date": f"2026-{m:02d}-01", "amount": 6875.00, "category": "salary", "merchant": "OGILVY GROUP INC", "recurring": True, "description": "Rachel bi-weekly 1", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": 6875.00, "category": "salary", "merchant": "OGILVY GROUP INC", "recurring": True, "description": "Rachel bi-weekly 2", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": 3333.33, "category": "salary", "merchant": "SPOTIFY USA INC", "recurring": True, "description": "Mike bi-weekly 1", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-15", "amount": 3333.33, "category": "salary", "merchant": "SPOTIFY USA INC", "recurring": True, "description": "Mike bi-weekly 2", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -2850.00, "category": "mortgage", "merchant": "WELLS FARGO HOME LENDING", "recurring": True, "description": "Mortgage payment", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -680.00, "category": "housing", "merchant": "ATLANTIC AVE CONDO ASSOC", "recurring": True, "description": "HOA/maintenance", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -4000.00, "category": "savings_transfer", "merchant": "SCHWAB BROKERAGE", "recurring": True, "description": "Investment transfer", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -2400.00, "category": "childcare", "merchant": "BRIGHT HORIZONS BROOKLYN", "recurring": True, "description": "Childcare", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -180.00, "category": "utilities", "merchant": "CONED ELECTRIC", "recurring": True, "description": "Electric", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -100.00, "category": "utilities", "merchant": "SPECTRUM INTERNET", "recurring": True, "description": "Internet/cable", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -220.00, "category": "insurance", "merchant": "ALLSTATE AUTO", "recurring": True, "description": "Auto insurance x2", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -100.00, "category": "insurance", "merchant": "LEMONADE CONDO", "recurring": True, "description": "Condo insurance", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -55.00, "category": "subscription", "merchant": "VERIZON WIRELESS", "recurring": True, "description": "Family phone plan", "transaction_type": "DEBIT"})

        # Cafe
        for d in range(1, 28, 2):
            if date(2026, m, d).weekday() < 5:
                txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-6.00 - (d % 3), 2), "category": "cafe", "merchant": random.choice(["BLUE BOTTLE COFFEE", "STUMPTOWN COFFEE", "DEVOCION BROOKLYN", "SEY COFFEE"]), "recurring": False, "description": "Coffee", "transaction_type": "DEBIT"})

        # Transport (subway)
        commute_days = [d for d in (base + timedelta(days=i) for i in range(28)) if d.month == m and d.weekday() < 5]
        for cd in commute_days[:20]:
            txns.append({"date": cd.isoformat(), "amount": -2.90, "category": "transport", "merchant": "MTA METROCARD", "recurring": False, "description": "Subway", "transaction_type": "DEBIT"})

        # Dining
        for d in [6, 13, 20, 27]:
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-65 - (d % 15), 2), "category": "dining", "merchant": random.choice(["LUCALI BROOKLYN", "OLMSTED RESTAURANT", "PETER LUGER STEAK", "ROBERTA'S PIZZA"]), "recurring": False, "description": "Family dinner", "transaction_type": "DEBIT"})

    return txns


def generate_wei():
    """Wei: 28, tech worker, Singapore, BTO first-timer, hawker food lover, gym rat."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)
        txns.append({"date": f"2026-{m:02d}-25", "amount": 5520.00, "category": "salary", "merchant": "GRAB HOLDINGS PTE LTD", "recurring": True, "description": "Monthly salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -2500.00, "category": "savings_transfer", "merchant": "OCBC 360 SAVINGS", "recurring": True, "description": "Savings transfer", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -89.00, "category": "fitness", "merchant": "ANYTIME FITNESS TOAPAYOH", "recurring": True, "description": "Gym membership", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -45.90, "category": "subscription", "merchant": "SINGTEL MOBILE", "recurring": True, "description": "Phone plan", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -12.98, "category": "subscription", "merchant": "NETFLIX SG", "recurring": True, "description": "Streaming", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -150.00, "category": "utilities", "merchant": "SP GROUP", "recurring": True, "description": "Utilities", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -120.00, "category": "insurance", "merchant": "AIA SINGAPORE", "recurring": True, "description": "Life insurance", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -60.00, "category": "insurance", "merchant": "NTUC INCOME", "recurring": True, "description": "Car insurance", "transaction_type": "DEBIT"})
        # MRT commute (5 days/week)
        commute_days = [d for d in (base + timedelta(days=i) for i in range(28)) if d.month == m and d.weekday() < 5]
        for cd in commute_days[:20]:
            txns.append({"date": cd.isoformat(), "amount": -2.10, "category": "transport", "merchant": "EZ-LINK MRT", "recurring": False, "description": "MRT to CBD", "transaction_type": "DEBIT"})
        # Cafe/kopi
        for d in range(1, 28, 2):
            if date(2026, m, d).weekday() < 6:
                txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-4.50 - (d % 3), 2), "category": "cafe", "merchant": random.choice(["TIONG HOON KOPI", "COMMON MAN COFFEE", "DUTCH COLONY", "NYLON COFFEE"]), "recurring": False, "description": "Kopi/coffee", "transaction_type": "DEBIT"})
        # Hawker/dining
        for d in [2, 5, 8, 11, 14, 17, 20, 23, 26]:
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-8 - (d % 5), 2), "category": "dining", "merchant": random.choice(["MAXWELL FOOD CENTRE", "LIAO FAN HAWKER", "TIAN TIAN CHICKEN RICE", "OLD AIRPORT RD FC"]), "recurring": False, "description": "Hawker food", "transaction_type": "DEBIT"})
    return txns


def generate_priya_sg():
    """Priya & Raj: 33, HDB upgraders, dual income, child, saving for condo."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)
        txns.append({"date": f"2026-{m:02d}-25", "amount": 8450.00, "category": "salary", "merchant": "SHOPEE PTE LTD", "recurring": True, "description": "Priya salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-25", "amount": 4200.00, "category": "salary", "merchant": "GOVTECH SINGAPORE", "recurring": True, "description": "Raj salary", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -85.00, "category": "housing", "merchant": "TAMPINES TOWN COUNCIL", "recurring": True, "description": "Conservancy charges", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -3000.00, "category": "savings_transfer", "merchant": "UOB ONE SAVINGS", "recurring": True, "description": "Savings transfer", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -1200.00, "category": "childcare", "merchant": "MY FIRST SKOOL TAMPINES", "recurring": True, "description": "Childcare", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -150.00, "category": "utilities", "merchant": "SP GROUP", "recurring": True, "description": "Utilities", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -200.00, "category": "insurance", "merchant": "PRUDENTIAL SINGAPORE", "recurring": True, "description": "Life insurance", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -150.00, "category": "insurance", "merchant": "AXA INSURANCE SG", "recurring": True, "description": "Car insurance", "transaction_type": "DEBIT"})
        # MRT
        commute_days = [d for d in (base + timedelta(days=i) for i in range(28)) if d.month == m and d.weekday() < 5]
        for cd in commute_days[:20]:
            txns.append({"date": cd.isoformat(), "amount": -3.20, "category": "transport", "merchant": "EZ-LINK MRT", "recurring": False, "description": "MRT commute", "transaction_type": "DEBIT"})
        # Cafe
        for d in range(2, 28, 3):
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-6.50 - (d % 3), 2), "category": "cafe", "merchant": random.choice(["STARBUCKS TAMPINES", "COFFEE BEAN CHANGI", "BACHA COFFEE"]), "recurring": False, "description": "Coffee", "transaction_type": "DEBIT"})
    return txns


def generate_julien():
    """Julien: 31, Capgemini CDI, Paris 11e, first-time buyer, cafe culture."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)
        txns.append({"date": f"2026-{m:02d}-28", "amount": 3250.00, "category": "salary", "merchant": "CAPGEMINI FRANCE SA", "recurring": True, "description": "Salaire net mensuel", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-01", "amount": -1100.00, "category": "rent", "merchant": "FONCIA GESTION", "recurring": True, "description": "Loyer", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -800.00, "category": "savings_transfer", "merchant": "LIVRET A BNP PARIBAS", "recurring": True, "description": "Epargne mensuelle", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -39.90, "category": "fitness", "merchant": "BASIC FIT BASTILLE", "recurring": True, "description": "Salle de sport", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -19.99, "category": "subscription", "merchant": "FREE MOBILE", "recurring": True, "description": "Forfait mobile", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -24.99, "category": "subscription", "merchant": "CANAL PLUS", "recurring": True, "description": "TV", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -65.00, "category": "insurance", "merchant": "MAIF ASSURANCE", "recurring": True, "description": "Auto", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -86.40, "category": "transport", "merchant": "NAVIGO RATP", "recurring": True, "description": "Pass Navigo mensuel", "transaction_type": "DEBIT"})
        # Cafe (Paris cafe culture)
        for d in range(1, 28, 2):
            if date(2026, m, d).weekday() < 6:
                txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-3.50 - (d % 2), 2), "category": "cafe", "merchant": random.choice(["CAFE OBERKAMPF", "BOOT CAFE PARIS", "TELESCOPE CAFE", "COUTUME CAFE"]), "recurring": False, "description": "Cafe", "transaction_type": "DEBIT"})
        # Dining
        for d in [5, 12, 19, 26]:
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-28 - (d % 8), 2), "category": "dining", "merchant": random.choice(["LE BOUILLON CHARTIER", "CHEZ JANOU", "PINK MAMMA", "BREIZH CAFE"]), "recurring": False, "description": "Restaurant", "transaction_type": "DEBIT"})
    return txns


def generate_claire():
    """Claire & Thomas: 37, Paris upgraders, dual CDI, 2 kids, saving for banlieue."""
    txns = []
    for month_offset in range(3):
        m = 3 + month_offset
        base = date(2026, m, 1)
        txns.append({"date": f"2026-{m:02d}-28", "amount": 4500.00, "category": "salary", "merchant": "L'OREAL FRANCE SA", "recurring": True, "description": "Claire salaire net", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-28", "amount": 2400.00, "category": "salary", "merchant": "THALES GROUP SA", "recurring": True, "description": "Thomas salaire net", "transaction_type": "CREDIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -1450.00, "category": "mortgage", "merchant": "BNP PARIBAS IMMOBILIER", "recurring": True, "description": "Credit immobilier", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-05", "amount": -280.00, "category": "housing", "merchant": "SYNDIC COPROPRIETE", "recurring": True, "description": "Charges copropriete", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-02", "amount": -1500.00, "category": "savings_transfer", "merchant": "ASSURANCE VIE AXA", "recurring": True, "description": "Epargne mensuelle", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-03", "amount": -650.00, "category": "childcare", "merchant": "CRECHE MUNICIPALE PARIS 4", "recurring": True, "description": "Creche 2 enfants", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -110.00, "category": "insurance", "merchant": "AXA ASSURANCE AUTO", "recurring": True, "description": "Auto", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-04", "amount": -70.00, "category": "insurance", "merchant": "MAIF MRH", "recurring": True, "description": "Habitation", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -86.40, "category": "transport", "merchant": "NAVIGO RATP", "recurring": True, "description": "Pass Navigo Claire", "transaction_type": "DEBIT"})
        txns.append({"date": f"2026-{m:02d}-06", "amount": -86.40, "category": "transport", "merchant": "NAVIGO RATP", "recurring": True, "description": "Pass Navigo Thomas", "transaction_type": "DEBIT"})
        # Cafe
        for d in range(1, 28, 3):
            txns.append({"date": f"2026-{m:02d}-{d:02d}", "amount": round(-4.20 - (d % 2), 2), "category": "cafe", "merchant": random.choice(["CAFE DE FLORE", "CARETTE PARIS", "MAISON PLISSON"]), "recurring": False, "description": "Cafe", "transaction_type": "DEBIT"})
    return txns


def main():
    profiles = {
        "sarah": generate_sarah(),
        "tom": generate_tom(),
        "james-priya": generate_james_priya(),
        "emma": generate_emma(),
        "liam": generate_liam(),
        "mei": generate_mei(),
        "marcus": generate_marcus(),
        "rachel": generate_rachel(),
        "wei": generate_wei(),
        "priya-sg": generate_priya_sg(),
        "julien": generate_julien(),
        "claire": generate_claire(),
    }

    ddb = boto3.resource("dynamodb", region_name=REGION)
    table = ddb.Table(TABLE)

    for pid, txns in profiles.items():
        # Save locally
        with open(f"data/personas/{pid}/transactions.json", "w") as f:
            json.dump(txns, f, indent=2)

        # Seed to DynamoDB
        table.put_item(Item={"profile_id": pid, "transactions": json.dumps(txns)})

        income = sum(t["amount"] for t in txns if t["amount"] > 0)
        print(f"{pid}: {len(txns)} txns, £{income:,.0f} income (3 months)")

    # Also seed any personas that have transaction files but aren't generated above
    personas_dir = Path(__file__).parent.parent / "personas"
    for persona_dir in sorted(personas_dir.iterdir()):
        if not persona_dir.is_dir():
            continue
        pid = persona_dir.name
        if pid in profiles:
            continue  # Already seeded above
        txn_file = persona_dir / "transactions.json"
        if txn_file.exists():
            txns = json.loads(txn_file.read_text())
            table.put_item(Item={"profile_id": pid, "transactions": json.dumps(txns)})
            income = sum(t["amount"] for t in txns if t["amount"] > 0)
            print(f"{pid}: {len(txns)} txns, £{income:,.0f} income (from file)")


if __name__ == "__main__":
    main()
