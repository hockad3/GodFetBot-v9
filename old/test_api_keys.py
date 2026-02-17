"""
API Key Test Script
Tests your configured API keys to make sure they work
"""

import requests
import json
from datetime import datetime

def test_the_odds_api(api_key):
    """Test The Odds API"""
    print("\n" + "="*60)
    print("Testing The Odds API...")
    print("="*60)
    
    try:
        # Test with NBA odds
        response = requests.get(
            "https://api.the-odds-api.com/v4/sports/basketball_nba/odds",
            params={
                'apiKey': api_key,
                'regions': 'us',
                'markets': 'h2h',
                'oddsFormat': 'american'
            },
            timeout=10
        )
        
        if response.status_code == 200:
            data = response.json()
            print(f"✅ SUCCESS - Found {len(data)} NBA games with odds")
            
            # Show first game as example
            if data:
                game = data[0]
                print(f"\nExample game:")
                print(f"  {game['home_team']} vs {game['away_team']}")
                print(f"  Commence time: {game['commence_time']}")
                print(f"  Bookmakers available: {len(game.get('bookmakers', []))}")
            
            # Check remaining quota
            remaining = response.headers.get('x-requests-remaining', 'Unknown')
            used = response.headers.get('x-requests-used', 'Unknown')
            print(f"\nAPI Usage:")
            print(f"  Requests remaining: {remaining}")
            print(f"  Requests used: {used}")
            
            return True
        else:
            print(f"❌ FAILED - Status code: {response.status_code}")
            print(f"Response: {response.text}")
            return False
            
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False


def test_coingecko_api(api_key):
    """Test CoinGecko API"""
    print("\n" + "="*60)
    print("Testing CoinGecko API...")
    print("="*60)
    
    try:
        headers = {}
        if api_key:
            headers['x-cg-pro-api-key'] = api_key
        
        # Test with Bitcoin and Ethereum prices
        response = requests.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={
                'ids': 'bitcoin,ethereum,solana',
                'vs_currencies': 'usd',
                'include_24hr_vol': 'true',
                'include_24hr_change': 'true',
                'include_last_updated_at': 'true'
            },
            headers=headers,
            timeout=10
        )
        
        if response.status_code == 200:
            data = response.json()
            print("✅ SUCCESS - Retrieved crypto prices")
            
            for coin_id, coin_data in data.items():
                print(f"\n{coin_id.upper()}:")
                print(f"  Price: ${coin_data['usd']:,.2f}")
                print(f"  24h Change: {coin_data.get('usd_24h_change', 0):+.2f}%")
                print(f"  24h Volume: ${coin_data.get('usd_24h_vol', 0):,.0f}")
                
                # Convert timestamp to readable format
                if 'last_updated_at' in coin_data:
                    last_update = datetime.fromtimestamp(coin_data['last_updated_at'])
                    print(f"  Last updated: {last_update.strftime('%Y-%m-%d %H:%M:%S')}")
            
            return True
        else:
            print(f"❌ FAILED - Status code: {response.status_code}")
            print(f"Response: {response.text}")
            return False
            
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False


def test_polymarket_api():
    """Test Polymarket API (no key needed)"""
    print("\n" + "="*60)
    print("Testing Polymarket API...")
    print("="*60)
    
    try:
        response = requests.get(
            "https://gamma-api.polymarket.com/markets",
            params={'limit': 5, 'active': True},
            timeout=10
        )
        
        if response.status_code == 200:
            markets = response.json()
            print(f"✅ SUCCESS - Found {len(markets)} active markets")
            
            # Show first market as example
            if markets:
                market = markets[0]
                print(f"\nExample market:")
                print(f"  Question: {market.get('question', 'Unknown')[:70]}...")
                print(f"  Volume: ${market.get('volume', 0):,.0f}")
                
                outcomes = market.get('outcomes', [])
                if outcomes:
                    print(f"  Current price (YES): {float(outcomes[0].get('price', 0)):.2%}")
            
            return True
        else:
            print(f"❌ FAILED - Status code: {response.status_code}")
            return False
            
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False


def main():
    """Run all API tests"""
    print("\n" + "="*60)
    print("🔍 API KEY VERIFICATION TEST")
    print("="*60)
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Load config
    try:
        with open('config.json', 'r') as f:
            config = json.load(f)
        
        api_keys = config.get('api_keys', {})
        print("\nLoaded configuration:")
        print(f"  The Odds API: {'✓ Configured' if api_keys.get('the_odds_api') else '✗ Not set'}")
        print(f"  CoinGecko API: {'✓ Configured' if api_keys.get('coingecko') else '✗ Not set'}")
        
    except FileNotFoundError:
        print("\n❌ ERROR: config.json not found!")
        print("Make sure config.json is in the same directory as this script.")
        return
    except Exception as e:
        print(f"\n❌ ERROR loading config: {e}")
        return
    
    # Run tests
    results = {
        'polymarket': test_polymarket_api(),
        'the_odds_api': test_the_odds_api(api_keys.get('the_odds_api')),
        'coingecko': test_coingecko_api(api_keys.get('coingecko'))
    }
    
    # Summary
    print("\n" + "="*60)
    print("📊 TEST SUMMARY")
    print("="*60)
    
    for api_name, result in results.items():
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{api_name.replace('_', ' ').title()}: {status}")
    
    all_passed = all(results.values())
    
    if all_passed:
        print("\n🎉 ALL TESTS PASSED!")
        print("Your bot is ready to run. Execute:")
        print("  python polymarket_bot_integrated.py")
    else:
        print("\n⚠️  SOME TESTS FAILED")
        print("Check the errors above and verify your API keys in config.json")
    
    print("="*60 + "\n")


if __name__ == "__main__":
    main()
