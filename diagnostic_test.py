"""
DIAGNOSTIC VERSION - Shows what markets are being scanned
Run this to verify the bot is connecting to Polymarket properly
"""

import requests
import time
from datetime import datetime

def test_polymarket_connection():
    """Test if we can fetch markets"""
    
    print("="*70)
    print("POLYMARKET CONNECTION TEST")
    print("="*70)
    
    try:
        print("\n[1/3] Fetching active markets...")
        r = requests.get(
            "https://gamma-api.polymarket.com/markets",
            params={"limit": 10, "active": True},
            timeout=3,
            verify=False
        )
        
        if r.status_code == 200:
            markets = r.json()
            print(f"SUCCESS - Got {len(markets)} markets")
            
            print(f"\n[2/3] Top 5 markets by volume:")
            sorted_markets = sorted(markets, key=lambda x: float(x.get('volume', 0)), reverse=True)
            
            for i, m in enumerate(sorted_markets[:5], 1):
                title = m.get('question', 'Unknown')[:60]
                volume = float(m.get('volume', 0))
                outcomes = m.get('outcomes', [])
                
                print(f"\n{i}. {title}")
                print(f"   Volume: ${volume:,.0f}")
                
                if outcomes:
                    yes_price = float(outcomes[0].get('price', 0))
                    if len(outcomes) > 1:
                        no_price = float(outcomes[1].get('price', 0))
                        total = yes_price + no_price
                        print(f"   YES: {yes_price:.2%} + NO: {no_price:.2%} = {total:.2%}")
                        
                        # Check for arbitrage
                        if total < 0.975:
                            spread = (1.0 - total) * 100
                            print(f"   ** ARBITRAGE OPPORTUNITY! Spread: {spread:.2f}% **")
                        elif total > 1.025:
                            spread = (total - 1.0) * 100
                            print(f"   ** REBALANCING OPPORTUNITY! Spread: {spread:.2f}% **")
                        else:
                            print(f"   (No arbitrage - too tight)")
                    else:
                        print(f"   Price: {yes_price:.2%}")
            
            print(f"\n[3/3] Analysis:")
            
            # Count potential opportunities
            arb_count = 0
            for m in sorted_markets[:20]:
                outcomes = m.get('outcomes', [])
                if len(outcomes) >= 2:
                    yes_price = float(outcomes[0].get('price', 0))
                    no_price = float(outcomes[1].get('price', 0))
                    total = yes_price + no_price
                    
                    if total < 0.975 or total > 1.025:
                        arb_count += 1
            
            print(f"   Markets scanned: {len(sorted_markets)}")
            print(f"   Potential opportunities in top 20: {arb_count}")
            
            if arb_count == 0:
                print(f"\n   DIAGNOSIS: Markets are currently EFFICIENT")
                print(f"   This is normal - arbitrage appears randomly")
                print(f"   Recommendation: Keep bot running, opportunities will come")
            else:
                print(f"\n   DIAGNOSIS: {arb_count} opportunities detected!")
                print(f"   Your bot should be finding these")
                print(f"   If not, try lowering min_edge to 1.0%")
            
        else:
            print(f"ERROR - Status code: {r.status_code}")
            
    except Exception as e:
        print(f"ERROR - {e}")
    
    print(f"\n{'='*70}\n")


def continuous_monitoring():
    """Monitor for opportunities"""
    
    print("Starting 1-minute monitoring test...")
    print("(Press Ctrl+C to stop)\n")
    
    for i in range(12):  # 12 cycles = 1 minute
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Scanning cycle {i+1}/12...")
        
        try:
            r = requests.get(
                "https://gamma-api.polymarket.com/markets",
                params={"limit": 30, "active": True},
                timeout=2,
                verify=False
            )
            
            if r.status_code == 200:
                markets = r.json()
                
                # Quick scan for arbitrage
                found = 0
                for m in markets[:20]:
                    outcomes = m.get('outcomes', [])
                    if len(outcomes) >= 2:
                        yes_price = float(outcomes[0].get('price', 0))
                        no_price = float(outcomes[1].get('price', 0))
                        total = yes_price + no_price
                        
                        if total < 0.975 or total > 1.025:
                            found += 1
                            title = m.get('question', '')[:50]
                            spread = abs(1.0 - total) * 100
                            print(f"   FOUND: {title} - Spread: {spread:.2f}%")
                
                if found == 0:
                    print(f"   No opportunities (markets efficient)")
                else:
                    print(f"   Total found: {found}")
        except:
            print(f"   Error fetching markets")
        
        time.sleep(5)
    
    print("\nMonitoring complete!")


if __name__ == "__main__":
    # Run connection test
    test_polymarket_connection()
    
    # Ask if user wants continuous monitoring
    print("Run 1-minute continuous monitoring? (y/n): ", end='')
    try:
        choice = input().strip().lower()
        if choice == 'y':
            continuous_monitoring()
    except KeyboardInterrupt:
        print("\n\nStopped!")
