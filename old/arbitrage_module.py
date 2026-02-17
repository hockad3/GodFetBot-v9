"""
HIGH-FREQUENCY ARBITRAGE MODULE
Cross-market arbitrage detection and execution

Monitors price discrepancies between:
- Polymarket vs Kalshi
- Polymarket vs Manifold  
- Polymarket vs PredictIt (if available)

Executes risk-free arbitrage when spread > fees
"""

import time
import requests
import logging
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import json

logger = logging.getLogger(__name__)


class ArbitrageOpportunity:
    """Represents a cross-market arbitrage opportunity"""
    
    def __init__(
        self,
        market_title: str,
        buy_market: str,
        buy_price: float,
        sell_market: str, 
        sell_price: float,
        edge: float,
        volume_available: float
    ):
        self.market_title = market_title
        self.buy_market = buy_market
        self.buy_price = buy_price
        self.sell_market = sell_market
        self.sell_price = sell_price
        self.edge = edge  # Net profit after fees
        self.volume_available = volume_available
        self.timestamp = datetime.now().isoformat()
        
    def expected_profit(self, bet_size: float) -> float:
        """Calculate expected profit for a given bet size"""
        # Check if this is a crypto arbitrage (has actual prices)
        if hasattr(self, 'buy_price_actual') and hasattr(self, 'sell_price_actual'):
            # Crypto arbitrage calculation
            # Buy BTC on cheaper exchange
            btc_amount = bet_size / self.buy_price_actual
            
            # Sell BTC on expensive exchange
            revenue = btc_amount * self.sell_price_actual
            
            # Account for fees
            cost_with_fees = bet_size * (1 + self._get_fee(self.buy_market))
            revenue_after_fees = revenue * (1 - self._get_fee(self.sell_market))
            
            profit = revenue_after_fees - cost_with_fees
            
            return profit
        else:
            # Prediction market arbitrage calculation
            # Buy on cheaper market
            cost = bet_size
            
            # Sell on expensive market
            revenue = bet_size * (self.sell_price / self.buy_price)
            
            # Account for fees (2% on each side)
            cost_with_fees = cost * 1.02
            revenue_after_fees = revenue * 0.98
            
            profit = revenue_after_fees - cost_with_fees
            
            return profit
    
    def _get_fee(self, exchange: str) -> float:
        """Get fee for an exchange"""
        fees = {
            'Binance': 0.001,
            'Coinbase': 0.005,
            'Kraken': 0.0016,
            'Bybit': 0.001,
            'Okx': 0.001,
            'Polymarket': 0.02,
            'Kalshi': 0.03,
            'Manifold': 0.00
        }
        return fees.get(exchange, 0.001)
    
    def is_profitable(self) -> bool:
        """Check if arbitrage is profitable after fees"""
        return self.edge > 0.04  # Need >4% spread to overcome 2% fees on each side
    
    def __repr__(self):
        return (f"Arbitrage({self.market_title[:40]}: "
                f"Buy {self.buy_market}@{self.buy_price:.2%}, "
                f"Sell {self.sell_market}@{self.sell_price:.2%}, "
                f"Edge: {self.edge:.2%})")


class HighFrequencyArbitrage:
    """
    High-frequency arbitrage scanner
    Scans multiple markets simultaneously for risk-free profit opportunities
    """
    
    def __init__(self, config: Dict):
        self.config = config
        self.api_keys = config.get('api_keys', {})
        
        # Cache for market data (very short TTL for HFT)
        self.polymarket_cache = {}
        self.kalshi_cache = {}
        self.manifold_cache = {}
        self.crypto_exchanges_cache = {}
        
        self.cache_ttl = 5  # 5 second cache (fast updates)
        
        # Track opportunities found
        self.opportunities_history = []
        
        # Minimum spread to consider (after fees)
        self.min_spread = 0.04  # 4% minimum spread
        self.min_crypto_spread = 0.003  # 0.3% for crypto (lower fees)
        
        # Fee structure
        self.polymarket_fee = 0.02  # 2%
        self.kalshi_fee = 0.03  # 3% on Kalshi
        self.manifold_fee = 0.00  # No fees on Manifold (play money)
        
        # Crypto exchange fees (maker/taker average)
        self.crypto_fees = {
            'binance': 0.001,  # 0.1%
            'coinbase': 0.005,  # 0.5%
            'kraken': 0.0016,  # 0.16%
            'bybit': 0.001,    # 0.1%
            'okx': 0.001       # 0.1%
        }
        
        logger.info("High-Frequency Arbitrage module initialized")
        logger.info("Crypto arbitrage enabled: Monitoring 5+ exchanges")
    
    def fetch_polymarket_markets(self) -> List[Dict]:
        """Fetch markets from Polymarket"""
        cache_key = 'polymarket_markets'
        
        # Check cache
        if cache_key in self.polymarket_cache:
            data, timestamp = self.polymarket_cache[cache_key]
            if time.time() - timestamp < self.cache_ttl:
                return data
        
        try:
            response = requests.get(
                "https://gamma-api.polymarket.com/markets",
                params={"limit": 100, "active": True},
                timeout=3
            )
            
            if response.status_code == 200:
                markets = response.json()
                self.polymarket_cache[cache_key] = (markets, time.time())
                return markets
        except Exception as e:
            logger.debug(f"Error fetching Polymarket: {e}")
        
        return []
    
    def fetch_kalshi_markets(self) -> List[Dict]:
        """Fetch markets from Kalshi"""
        cache_key = 'kalshi_markets'
        
        if cache_key in self.kalshi_cache:
            data, timestamp = self.kalshi_cache[cache_key]
            if time.time() - timestamp < self.cache_ttl:
                return data
        
        try:
            response = requests.get(
                "https://api.elections.kalshi.com/trade-api/v2/markets",
                params={'status': 'open', 'limit': 100},
                timeout=3
            )
            
            if response.status_code == 200:
                data = response.json()
                markets = data.get('markets', [])
                self.kalshi_cache[cache_key] = (markets, time.time())
                return markets
        except Exception as e:
            logger.debug(f"Error fetching Kalshi: {e}")
        
        return []
    
    def fetch_manifold_markets(self) -> List[Dict]:
        """Fetch markets from Manifold"""
        cache_key = 'manifold_markets'
        
        if cache_key in self.manifold_cache:
            data, timestamp = self.manifold_cache[cache_key]
            if time.time() - timestamp < self.cache_ttl:
                return data
        
        try:
            response = requests.get(
                "https://api.manifold.markets/v0/markets",
                params={'limit': 100},
                timeout=3
            )
            
            if response.status_code == 200:
                markets = response.json()
                # Filter for binary markets only
                binary_markets = [m for m in markets if m.get('outcomeType') == 'BINARY']
                self.manifold_cache[cache_key] = (binary_markets, time.time())
                return binary_markets
        except Exception as e:
            logger.debug(f"Error fetching Manifold: {e}")
        
        return []
    
    def fetch_crypto_prices(self) -> Dict[str, Dict]:
        """
        Fetch BTC/USDT prices from multiple exchanges
        Returns: {exchange_name: {'price': float, 'timestamp': float}}
        """
        cache_key = 'crypto_prices'
        
        if cache_key in self.crypto_exchanges_cache:
            data, timestamp = self.crypto_exchanges_cache[cache_key]
            if time.time() - timestamp < 2:  # 2 second cache for crypto
                return data
        
        prices = {}
        
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(self._fetch_binance_price): 'binance',
                executor.submit(self._fetch_coinbase_price): 'coinbase',
                executor.submit(self._fetch_kraken_price): 'kraken',
                executor.submit(self._fetch_bybit_price): 'bybit',
                executor.submit(self._fetch_okx_price): 'okx'
            }
            
            for future in as_completed(futures):
                exchange = futures[future]
                try:
                    price = future.result(timeout=2)
                    if price:
                        prices[exchange] = {
                            'price': price,
                            'timestamp': time.time()
                        }
                except Exception as e:
                    logger.debug(f"Error fetching {exchange}: {e}")
        
        if prices:
            self.crypto_exchanges_cache[cache_key] = (prices, time.time())
        
        return prices
    
    def _fetch_binance_price(self) -> Optional[float]:
        """Fetch BTC price from Binance"""
        try:
            response = requests.get(
                "https://api.binance.com/api/v3/ticker/price",
                params={'symbol': 'BTCUSDT'},
                timeout=1.5
            )
            if response.status_code == 200:
                data = response.json()
                return float(data['price'])
        except:
            pass
        return None
    
    def _fetch_coinbase_price(self) -> Optional[float]:
        """Fetch BTC price from Coinbase"""
        try:
            response = requests.get(
                "https://api.coinbase.com/v2/prices/BTC-USD/spot",
                timeout=1.5
            )
            if response.status_code == 200:
                data = response.json()
                return float(data['data']['amount'])
        except:
            pass
        return None
    
    def _fetch_kraken_price(self) -> Optional[float]:
        """Fetch BTC price from Kraken"""
        try:
            response = requests.get(
                "https://api.kraken.com/0/public/Ticker",
                params={'pair': 'XBTUSD'},
                timeout=1.5
            )
            if response.status_code == 200:
                data = response.json()
                result = data.get('result', {})
                if 'XXBTZUSD' in result:
                    return float(result['XXBTZUSD']['c'][0])
        except:
            pass
        return None
    
    def _fetch_bybit_price(self) -> Optional[float]:
        """Fetch BTC price from Bybit"""
        try:
            response = requests.get(
                "https://api.bybit.com/v5/market/tickers",
                params={'category': 'spot', 'symbol': 'BTCUSDT'},
                timeout=1.5
            )
            if response.status_code == 200:
                data = response.json()
                result = data.get('result', {}).get('list', [])
                if result:
                    return float(result[0]['lastPrice'])
        except:
            pass
        return None
    
    def _fetch_okx_price(self) -> Optional[float]:
        """Fetch BTC price from OKX"""
        try:
            response = requests.get(
                "https://www.okx.com/api/v5/market/ticker",
                params={'instId': 'BTC-USDT'},
                timeout=1.5
            )
            if response.status_code == 200:
                data = response.json()
                result = data.get('data', [])
                if result:
                    return float(result[0]['last'])
        except:
            pass
        return None
    
    def normalize_title(self, title: str) -> str:
        """Normalize market title for matching"""
        # Remove common variations
        title = title.lower()
        title = title.replace('?', '')
        title = title.replace('!', '')
        title = title.replace('.', '')
        
        # Remove extra whitespace
        title = ' '.join(title.split())
        
        return title
    
    def titles_match(self, title1: str, title2: str, threshold: float = 0.7) -> bool:
        """Check if two market titles refer to the same event"""
        norm1 = self.normalize_title(title1)
        norm2 = self.normalize_title(title2)
        
        # Exact match
        if norm1 == norm2:
            return True
        
        # Word overlap similarity
        words1 = set(norm1.split())
        words2 = set(norm2.split())
        
        # Remove very common words
        stop_words = {'will', 'the', 'a', 'an', 'be', 'in', 'on', 'at', 'to', 'for', 'of', 'by'}
        words1 = words1 - stop_words
        words2 = words2 - stop_words
        
        if not words1 or not words2:
            return False
        
        # Jaccard similarity
        intersection = len(words1 & words2)
        union = len(words1 | words2)
        
        similarity = intersection / union if union > 0 else 0
        
        return similarity >= threshold
    
    def find_arbitrage_opportunities(self) -> List[ArbitrageOpportunity]:
        """
        Scan all markets for arbitrage opportunities
        Returns list of profitable arbitrage trades
        """
        opportunities = []
        
        # Fetch all markets in parallel
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(self.fetch_polymarket_markets): 'polymarket',
                executor.submit(self.fetch_kalshi_markets): 'kalshi',
                executor.submit(self.fetch_manifold_markets): 'manifold',
                executor.submit(self.fetch_crypto_prices): 'crypto'
            }
            
            results = {}
            for future in as_completed(futures):
                market_name = futures[future]
                try:
                    results[market_name] = future.result(timeout=5)
                except Exception as e:
                    logger.debug(f"Error fetching {market_name}: {e}")
                    results[market_name] = [] if market_name != 'crypto' else {}
        
        polymarket_markets = results.get('polymarket', [])
        kalshi_markets = results.get('kalshi', [])
        manifold_markets = results.get('manifold', [])
        crypto_prices = results.get('crypto', {})
        
        logger.debug(f"Scanning: {len(polymarket_markets)} Polymarket, "
                    f"{len(kalshi_markets)} Kalshi, {len(manifold_markets)} Manifold, "
                    f"{len(crypto_prices)} Crypto exchanges")
        
        # CRYPTO ARBITRAGE: Compare prices across exchanges
        if len(crypto_prices) >= 2:
            crypto_arb = self._find_crypto_arbitrage(crypto_prices)
            opportunities.extend(crypto_arb)
        
        # PREDICTION MARKET ARBITRAGE
        # Compare Polymarket vs Kalshi
        opportunities.extend(
            self._compare_markets(polymarket_markets, kalshi_markets, 'Polymarket', 'Kalshi')
        )
        
        # Compare Polymarket vs Manifold (informational - Manifold is play money)
        opportunities.extend(
            self._compare_markets(polymarket_markets, manifold_markets, 'Polymarket', 'Manifold')
        )
        
        # Compare Kalshi vs Manifold
        opportunities.extend(
            self._compare_markets(kalshi_markets, manifold_markets, 'Kalshi', 'Manifold')
        )
        
        # Filter for profitable opportunities
        profitable = [opp for opp in opportunities if opp.is_profitable()]
        
        # Sort by edge (highest first)
        profitable.sort(key=lambda x: x.edge, reverse=True)
        
        # Log opportunities found
        if profitable:
            logger.info(f"🎯 Found {len(profitable)} arbitrage opportunities!")
            for opp in profitable[:5]:  # Log top 5
                logger.info(f"   {opp}")
        
        return profitable
    
    def _compare_markets(
        self, 
        markets1: List[Dict], 
        markets2: List[Dict],
        market1_name: str,
        market2_name: str
    ) -> List[ArbitrageOpportunity]:
        """Compare two market sources for arbitrage"""
        opportunities = []
        
        for m1 in markets1:
            # Get market details
            title1 = m1.get('question', m1.get('title', ''))
            
            # Get price (different API formats)
            if market1_name == 'Polymarket':
                outcomes = m1.get('outcomes', [])
                if not outcomes:
                    continue
                price1 = float(outcomes[0].get('price', 0))
                volume1 = float(m1.get('volume', 0))
            elif market1_name == 'Kalshi':
                price1 = m1.get('yes_bid', 0) / 100  # Kalshi uses cents
                volume1 = m1.get('volume', 0)
            elif market1_name == 'Manifold':
                price1 = m1.get('probability', 0)
                volume1 = m1.get('volume', 0)
            else:
                continue
            
            # Skip if price invalid
            if price1 <= 0 or price1 >= 1:
                continue
            
            # Find matching market in market2
            for m2 in markets2:
                title2 = m2.get('question', m2.get('title', ''))
                
                # Check if titles match
                if not self.titles_match(title1, title2):
                    continue
                
                # Get price from market2
                if market2_name == 'Polymarket':
                    outcomes = m2.get('outcomes', [])
                    if not outcomes:
                        continue
                    price2 = float(outcomes[0].get('price', 0))
                    volume2 = float(m2.get('volume', 0))
                elif market2_name == 'Kalshi':
                    price2 = m2.get('yes_bid', 0) / 100
                    volume2 = m2.get('volume', 0)
                elif market2_name == 'Manifold':
                    price2 = m2.get('probability', 0)
                    volume2 = m2.get('volume', 0)
                else:
                    continue
                
                if price2 <= 0 or price2 >= 1:
                    continue
                
                # Calculate spread
                spread = abs(price1 - price2)
                
                # Determine buy/sell direction
                if price1 < price2:
                    buy_market = market1_name
                    buy_price = price1
                    sell_market = market2_name
                    sell_price = price2
                    volume = min(volume1, volume2)
                else:
                    buy_market = market2_name
                    buy_price = price2
                    sell_market = market1_name
                    sell_price = price1
                    volume = min(volume1, volume2)
                
                # Calculate edge after fees
                # Need to overcome fees on both sides
                total_fees = self._get_total_fees(buy_market, sell_market)
                edge = spread - total_fees
                
                # Only create opportunity if spread > minimum
                if edge > self.min_spread and volume > 100:
                    opp = ArbitrageOpportunity(
                        market_title=title1,
                        buy_market=buy_market,
                        buy_price=buy_price,
                        sell_market=sell_market,
                        sell_price=sell_price,
                        edge=edge,
                        volume_available=volume
                    )
                    opportunities.append(opp)
                    break  # Found match, move to next m1
        
        return opportunities
    
    def _get_total_fees(self, market1: str, market2: str) -> float:
        """Get total fees for trading on both markets"""
        fee_map = {
            'Polymarket': self.polymarket_fee,
            'Kalshi': self.kalshi_fee,
            'Manifold': self.manifold_fee
        }
        
        # Add crypto exchange fees
        fee_map.update(self.crypto_fees)
        
        return fee_map.get(market1, 0.02) + fee_map.get(market2, 0.02)
    
    def _find_crypto_arbitrage(self, prices: Dict[str, Dict]) -> List[ArbitrageOpportunity]:
        """
        Find arbitrage opportunities across crypto exchanges
        
        Args:
            prices: {exchange_name: {'price': float, 'timestamp': float}}
        
        Returns:
            List of crypto arbitrage opportunities
        """
        opportunities = []
        
        if len(prices) < 2:
            return opportunities
        
        # Compare all exchange pairs
        exchanges = list(prices.keys())
        
        for i, exchange1 in enumerate(exchanges):
            for exchange2 in exchanges[i+1:]:
                price1 = prices[exchange1]['price']
                price2 = prices[exchange2]['price']
                
                # Calculate spread as percentage
                if price1 < price2:
                    buy_exchange = exchange1
                    buy_price = price1
                    sell_exchange = exchange2
                    sell_price = price2
                else:
                    buy_exchange = exchange2
                    buy_price = price2
                    sell_exchange = exchange1
                    sell_price = price1
                
                # Calculate spread percentage
                spread_pct = (sell_price - buy_price) / buy_price
                
                # Calculate fees
                buy_fee = self.crypto_fees.get(buy_exchange, 0.001)
                sell_fee = self.crypto_fees.get(sell_exchange, 0.001)
                total_fees = buy_fee + sell_fee
                
                # Net edge after fees
                edge = spread_pct - total_fees
                
                # Only create opportunity if profitable (edge > 0.3% for crypto)
                if edge > self.min_crypto_spread:
                    # Calculate in USD terms
                    spread_usd = sell_price - buy_price
                    
                    opp = ArbitrageOpportunity(
                        market_title=f"BTC/USDT @ ${buy_price:,.2f}",
                        buy_market=buy_exchange.capitalize(),
                        buy_price=buy_price / 100000,  # Normalize to 0-1 for compatibility
                        sell_market=sell_exchange.capitalize(),
                        sell_price=sell_price / 100000,
                        edge=edge,
                        volume_available=10000  # Assume $10k available (conservative)
                    )
                    
                    # Add extra info for crypto
                    opp.crypto_spread_usd = spread_usd
                    opp.buy_price_actual = buy_price
                    opp.sell_price_actual = sell_price
                    
                    opportunities.append(opp)
        
        return opportunities
    
    def calculate_optimal_position_size(
        self, 
        opportunity: ArbitrageOpportunity,
        bankroll: float,
        max_position_pct: float = 0.10  # Max 10% of bankroll per arb
    ) -> float:
        """
        Calculate optimal position size for arbitrage
        
        For arbitrage, we want to maximize profit while respecting limits
        """
        # Maximum based on volume available
        max_by_volume = opportunity.volume_available * 0.5  # Take max 50% of volume
        
        # Maximum based on bankroll
        max_by_bankroll = bankroll * max_position_pct
        
        # Take the minimum
        position_size = min(max_by_volume, max_by_bankroll)
        
        # Ensure minimum viable size
        if position_size < 10:  # Min $10 to make fees worthwhile
            return 0
        
        return position_size
    
    def execute_arbitrage(
        self, 
        opportunity: ArbitrageOpportunity,
        position_size: float
    ) -> Dict:
        """
        Execute arbitrage trade
        
        NOTE: This is a placeholder - actual execution requires:
        1. Polymarket SDK integration
        2. Kalshi API authentication
        3. Simultaneous order placement
        4. Position monitoring
        """
        logger.info(f"📊 ARBITRAGE OPPORTUNITY:")
        logger.info(f"   Market: {opportunity.market_title[:60]}")
        logger.info(f"   Buy: {opportunity.buy_market} @ {opportunity.buy_price:.2%}")
        logger.info(f"   Sell: {opportunity.sell_market} @ {opportunity.sell_price:.2%}")
        logger.info(f"   Edge: {opportunity.edge:.2%}")
        logger.info(f"   Position: ${position_size:.2f}")
        logger.info(f"   Expected Profit: ${opportunity.expected_profit(position_size):.2f}")
        
        # TODO: Implement actual execution
        result = {
            'opportunity': opportunity,
            'position_size': position_size,
            'expected_profit': opportunity.expected_profit(position_size),
            'status': 'simulated',  # Change to 'executed' when implemented
            'timestamp': datetime.now().isoformat()
        }
        
        return result
    
    def run_continuous_scan(
        self,
        scan_interval_seconds: float = 10,  # Scan every 10 seconds for HFT
        max_iterations: Optional[int] = None
    ):
        """
        Run continuous arbitrage scanning
        
        Args:
            scan_interval_seconds: How often to scan (default 10 seconds)
            max_iterations: Max scans to run (None = infinite)
        """
        logger.info("=" * 70)
        logger.info("🚀 HIGH-FREQUENCY ARBITRAGE SCANNER STARTED")
        logger.info("=" * 70)
        logger.info(f"Scan Interval: {scan_interval_seconds} seconds")
        logger.info(f"Min Spread: {self.min_spread:.2%}")
        logger.info("=" * 70)
        
        iteration = 0
        
        try:
            while max_iterations is None or iteration < max_iterations:
                iteration += 1
                
                logger.info(f"\n🔍 Scan #{iteration} - {datetime.now().strftime('%H:%M:%S')}")
                
                # Find opportunities
                opportunities = self.find_arbitrage_opportunities()
                
                if opportunities:
                    logger.info(f"\n✨ Found {len(opportunities)} arbitrage opportunities:")
                    
                    for i, opp in enumerate(opportunities[:5], 1):  # Show top 5
                        profit_100 = opp.expected_profit(100)
                        logger.info(f"\n{i}. {opp.market_title[:60]}")
                        logger.info(f"   Buy: {opp.buy_market} @ {opp.buy_price:.2%}")
                        logger.info(f"   Sell: {opp.sell_market} @ {opp.sell_price:.2%}")
                        logger.info(f"   Net Edge: {opp.edge:.2%}")
                        logger.info(f"   Profit on $100: ${profit_100:.2f}")
                else:
                    logger.info("😔 No arbitrage opportunities found this scan")
                
                # Wait for next scan
                if max_iterations is None or iteration < max_iterations:
                    logger.info(f"\n⏰ Next scan in {scan_interval_seconds} seconds...")
                    time.sleep(scan_interval_seconds)
        
        except KeyboardInterrupt:
            logger.info("\n\n👋 Arbitrage scanner stopped by user")
        except Exception as e:
            logger.error(f"\n\n❌ Error in arbitrage scanner: {e}")
            import traceback
            traceback.print_exc()


# Example usage
if __name__ == "__main__":
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Load config
    try:
        with open('config.json', 'r') as f:
            config = json.load(f)
    except:
        config = {}
    
    # Create arbitrage scanner
    arb = HighFrequencyArbitrage(config)
    
    # Run continuous scanning
    arb.run_continuous_scan(
        scan_interval_seconds=10,  # Scan every 10 seconds
        max_iterations=10  # Run 10 scans for demo
    )
