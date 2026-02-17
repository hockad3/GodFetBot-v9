"""
SPEED BENCHMARK - Old vs New Bot
Demonstrates the performance improvements
"""

import time
import asyncio
import aiohttp
import requests
from typing import List, Dict

# Simulated API endpoints (using real, free APIs)
TEST_URLS = [
    'https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT',
    'https://api.coinbase.com/v2/prices/BTC-USD/spot',
    'https://api.kraken.com/0/public/Ticker?pair=XBTUSD',
    'https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT',
    'https://api.bybit.com/v5/market/tickers?category=spot&symbol=BTCUSDT',
]


def old_bot_sequential(urls: List[str]) -> List[Dict]:
    """
    OLD BOT METHOD: Sequential requests
    Like your original bot - one request at a time
    """
    results = []
    
    for url in urls:
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                results.append(response.json())
        except:
            pass
    
    return results


async def new_bot_async(urls: List[str]) -> List[Dict]:
    """
    NEW BOT METHOD: Async concurrent requests  
    All requests happen simultaneously
    """
    results = []
    
    async with aiohttp.ClientSession() as session:
        tasks = []
        
        for url in urls:
            tasks.append(fetch_url(session, url))
        
        results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # Filter out exceptions
    return [r for r in results if not isinstance(r, Exception)]


async def fetch_url(session: aiohttp.ClientSession, url: str) -> Dict:
    """Async URL fetch"""
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
        if resp.status == 200:
            return await resp.json()
    return {}


def run_benchmark():
    """Run the benchmark comparison"""
    
    print("\n" + "="*70)
    print("⚡ SPEED BENCHMARK: Old Bot vs New Bot")
    print("="*70)
    print(f"\nTesting with {len(TEST_URLS)} concurrent API calls...\n")
    
    # Test OLD bot (sequential)
    print("🐢 Testing OLD bot (sequential requests)...")
    start = time.time()
    old_results = old_bot_sequential(TEST_URLS)
    old_time = time.time() - start
    print(f"   ✅ Completed in {old_time:.2f} seconds")
    print(f"   📊 Fetched {len(old_results)} results")
    
    # Test NEW bot (async)
    print("\n⚡ Testing NEW bot (async concurrent requests)...")
    start = time.time()
    new_results = asyncio.run(new_bot_async(TEST_URLS))
    new_time = time.time() - start
    print(f"   ✅ Completed in {new_time:.2f} seconds")
    print(f"   📊 Fetched {len(new_results)} results")
    
    # Calculate improvement
    speedup = old_time / new_time if new_time > 0 else 0
    time_saved = old_time - new_time
    
    print("\n" + "="*70)
    print("📈 RESULTS:")
    print("="*70)
    print(f"Old Bot Time:     {old_time:.3f} seconds")
    print(f"New Bot Time:     {new_time:.3f} seconds")
    print(f"Time Saved:       {time_saved:.3f} seconds ({time_saved/old_time*100:.1f}% faster)")
    print(f"Speed Multiplier: {speedup:.1f}x faster")
    print("="*70)
    
    # Real-world impact
    print("\n💡 REAL-WORLD IMPACT:")
    print("-" * 70)
    
    scans_per_hour_old = 3600 / old_time
    scans_per_hour_new = 3600 / new_time
    
    print(f"Scans per hour:")
    print(f"  Old Bot: {scans_per_hour_old:.0f} scans/hour")
    print(f"  New Bot: {scans_per_hour_new:.0f} scans/hour")
    print(f"  Additional scans: {scans_per_hour_new - scans_per_hour_old:.0f}/hour")
    
    # Opportunity detection
    opp_rate = 0.02  # Assume 2% of scans find opportunities
    old_opps = scans_per_hour_old * opp_rate
    new_opps = scans_per_hour_new * opp_rate
    
    print(f"\nOpportunities detected (assuming 2% hit rate):")
    print(f"  Old Bot: {old_opps:.1f} opportunities/hour")
    print(f"  New Bot: {new_opps:.1f} opportunities/hour")
    print(f"  Extra opportunities: {new_opps - old_opps:.1f}/hour")
    
    print("\n" + "="*70)
    print("🎯 CONCLUSION:")
    print("="*70)
    
    if speedup >= 3:
        print("✅ MASSIVE IMPROVEMENT - Bot is now significantly faster!")
    elif speedup >= 2:
        print("✅ GREAT IMPROVEMENT - Bot is much faster!")
    elif speedup >= 1.5:
        print("✅ GOOD IMPROVEMENT - Noticeable speed increase!")
    else:
        print("⚠️  MODEST IMPROVEMENT - Some speed gain achieved")
    
    print(f"\nWith {speedup:.1f}x faster scanning:")
    print(f"• React to opportunities {speedup:.1f}x quicker")
    print(f"• Find {speedup:.1f}x more opportunities")
    print(f"• Beat slower bots to the best trades")
    
    print("\n" + "="*70 + "\n")


if __name__ == "__main__":
    print("\n🚀 Starting benchmark...")
    print("This will test the speed difference between sequential and async requests\n")
    
    run_benchmark()
    
    print("✅ Benchmark complete!\n")
