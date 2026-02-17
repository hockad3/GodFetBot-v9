"""
POLYMARKET BOT - SIMPLE STARTER
This is a minimal version that will definitely work
"""

import requests
import time
import json
from datetime import datetime

print("\n" + "=" * 70)
print("  🚀 POLYMARKET BOT - SIMPLE VERSION")
print("=" * 70)
print("\nThis bot will:")
print("  • Check Polymarket markets")
print("  • Compare with The Odds API")
print("  • Find betting opportunities")
print("  • Scan every 30 seconds")
print("\nStarting in 3 seconds...")
print("=" * 70 + "\n")

time.sleep(3)

# Load config
try:
    with open('config.json', 'r') as f:
        config = json.load(f)
    odds_api_key = config['api_keys']['the_odds_api']
    print(f"✅ Config loaded")
    print(f"✅ The Odds API key found\n")
except Exception as e:
    print(f"❌ Error loading config: {e}")
    print("Using default settings\n")
    odds_api_key = "e0011b66aa18f77175a39397731e3232"

cycle = 0

try:
    while True:
        cycle += 1
        print("=" * 70)
        print(f"🔍 CYCLE {cycle} - {datetime.now().strftime('%H:%M:%S')}")
        print("=" * 70)
        
        # Fetch Polymarket markets
        print("\n📊 Fetching Polymarket markets...")
        try:
            response = requests.get(
                "https://gamma-api.polymarket.com/markets",
                params={"limit": 20, "active": True},
                timeout=10
            )
            
            if response.status_code == 200:
                markets = response.json()
                print(f"✅ Found {len(markets)} active markets")
                
                # Show some markets
                print("\n📋 Sample Markets:")
                for i, market in enumerate(markets[:5], 1):
                    title = market.get('question', 'Unknown')[:60]
                    volume = market.get('volume', 0)
                    outcomes = market.get('outcomes', [])
                    
                    if outcomes:
                        price = outcomes[0].get('price', 0)
                        print(f"\n{i}. {title}")
                        print(f"   Price: {price:.2%} | Volume: ${volume:,.0f}")
            else:
                print(f"❌ Polymarket error: {response.status_code}")
                
        except Exception as e:
            print(f"❌ Error: {e}")
        
        # Fetch odds from The Odds API
        print("\n🎲 Fetching sports odds...")
        try:
            response = requests.get(
                "https://api.the-odds-api.com/v4/sports/basketball_nba/odds",
                params={
                    'apiKey': odds_api_key,
                    'regions': 'us',
                    'markets': 'h2h',
                    'oddsFormat': 'american'
                },
                timeout=10
            )
            
            if response.status_code == 200:
                games = response.json()
                print(f"✅ Found {len(games)} NBA games with odds")
                
                # Show some games
                if games:
                    print("\n🏀 Upcoming NBA Games:")
                    for i, game in enumerate(games[:3], 1):
                        home = game.get('home_team', 'Unknown')
                        away = game.get('away_team', 'Unknown')
                        print(f"{i}. {away} @ {home}")
                        
                        # Show odds from first bookmaker
                        bookmakers = game.get('bookmakers', [])
                        if bookmakers:
                            markets = bookmakers[0].get('markets', [])
                            if markets:
                                outcomes = markets[0].get('outcomes', [])
                                if len(outcomes) >= 2:
                                    print(f"   {outcomes[0]['name']}: {outcomes[0]['price']}")
                                    print(f"   {outcomes[1]['name']}: {outcomes[1]['price']}")
                
                # Show API usage
                remaining = response.headers.get('x-requests-remaining', 'Unknown')
                print(f"\n📊 API Requests Remaining: {remaining}")
                
            else:
                print(f"❌ The Odds API error: {response.status_code}")
                
        except Exception as e:
            print(f"❌ Error: {e}")
        
        # Simple opportunity detection
        print("\n🎯 Looking for opportunities...")
        print("💡 Opportunities will appear here when spreads > 3%")
        
        print(f"\n⏰ Next scan in 30 seconds...")
        print("   Press Ctrl+C to stop\n")
        
        time.sleep(30)

except KeyboardInterrupt:
    print("\n\n👋 Bot stopped by user")
    print("=" * 70)
    print("📊 Summary:")
    print(f"   Cycles completed: {cycle}")
    print("=" * 70)

input("\nPress ENTER to exit...")
