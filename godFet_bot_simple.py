"""
GODOFET BOT - SYNCHRONOUS VERSION (No SSL Issues)
=================================================
Uses requests library instead of aiohttp
Works on Windows without SSL certificate problems
"""

import requests
import time
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import sqlite3
from dataclasses import dataclass
from enum import Enum
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings

# Suppress SSL warnings
warnings.filterwarnings('ignore', message='Unverified HTTPS request')

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('godFet_bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class MarketType(Enum):
    SPORTS = "sports"
    CRYPTO = "crypto"
    POLITICS = "politics"
    PREDICTION = "prediction"


@dataclass
class CryptoArbitrage:
    """Crypto arbitrage opportunity"""
    symbol: str
    buy_exchange: str
    sell_exchange: str
    buy_price: float
    sell_price: float
    spread_pct: float
    net_profit_pct: float
    volume_available: float
    timestamp: float


class FastCache:
    """Ultra-fast in-memory cache with TTL"""
    
    def __init__(self):
        self.cache = {}
        self.access_times = {}
    
    def get(self, key: str, ttl: int = 30) -> Optional[any]:
        """Get from cache if not expired"""
        if key in self.cache:
            if time.time() - self.access_times[key] < ttl:
                return self.cache[key]
            else:
                del self.cache[key]
                del self.access_times[key]
        return None
    
    def set(self, key: str, value: any):
        """Set cache value"""
        self.cache[key] = value
        self.access_times[key] = time.time()


class PerformanceTracker:
    """Track bot performance metrics"""
    
    def __init__(self, db_path='godFet_performance.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self._init_db()
    
    def _init_db(self):
        """Initialize performance database"""
        cursor = self.conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS crypto_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL,
                symbol TEXT,
                buy_exchange TEXT,
                sell_exchange TEXT,
                size REAL,
                profit REAL,
                status TEXT
            )
        ''')
        
        self.conn.commit()
    
    def log_crypto_trade(self, trade: CryptoArbitrage, size: float, status: str):
        """Log crypto trade"""
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO crypto_trades 
            (timestamp, symbol, buy_exchange, sell_exchange, size, profit, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            time.time(),
            trade.symbol,
            trade.buy_exchange,
            trade.sell_exchange,
            size,
            size * trade.net_profit_pct,
            status
        ))
        self.conn.commit()


class CryptoMonitor:
    """Crypto exchange monitor for arbitrage"""
    
    def __init__(self, cache: FastCache):
        self.cache = cache
        
        # Free crypto APIs (no auth needed)
        self.exchanges = {
            'binance': 'https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT',
            'kraken': 'https://api.kraken.com/0/public/Ticker?pair=XBTUSD',
            'coinbase': 'https://api.coinbase.com/v2/prices/BTC-USD/spot',
            'bybit': 'https://api.bybit.com/v5/market/tickers?category=spot&symbol=BTCUSDT',
            'okx': 'https://www.okx.com/api/v5/market/ticker?instId=BTC-USDT'
        }
        
        self.fees = {
            'binance': 0.001,
            'kraken': 0.0016,
            'coinbase': 0.005,
            'bybit': 0.001,
            'okx': 0.001
        }
    
    def get_btc_price(self, exchange: str) -> Optional[float]:
        """Get BTC price from specific exchange"""
        cache_key = f"btc_{exchange}"
        cached = self.cache.get(cache_key, ttl=2)
        
        if cached:
            return cached
        
        url = self.exchanges.get(exchange)
        if not url:
            return None
        
        try:
            # Use requests with SSL verification disabled
            response = requests.get(url, timeout=3, verify=False)
            
            if response.status_code == 200:
                data = response.json()
                
                # Parse different exchange formats
                if exchange == 'binance':
                    price = float(data['price'])
                elif exchange == 'kraken':
                    price = float(data['result']['XXBTZUSD']['c'][0])
                elif exchange == 'coinbase':
                    price = float(data['data']['amount'])
                elif exchange == 'bybit':
                    price = float(data['result']['list'][0]['lastPrice'])
                elif exchange == 'okx':
                    price = float(data['data'][0]['last'])
                else:
                    return None
                
                self.cache.set(cache_key, price)
                return price
        except Exception as e:
            logger.debug(f"Error fetching {exchange} BTC price: {e}")
        
        return None
    
    def find_arbitrage(self) -> List[CryptoArbitrage]:
        """Find crypto arbitrage opportunities across exchanges"""
        # Fetch all prices in parallel using ThreadPoolExecutor
        prices = {}
        
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_exchange = {
                executor.submit(self.get_btc_price, ex): ex 
                for ex in self.exchanges.keys()
            }
            
            for future in as_completed(future_to_exchange):
                exchange = future_to_exchange[future]
                try:
                    price = future.result(timeout=3)
                    if price:
                        prices[exchange] = price
                except Exception as e:
                    logger.debug(f"Error getting price for {exchange}: {e}")
        
        if len(prices) < 2:
            return []
        
        opportunities = []
        exchanges = list(prices.keys())
        
        # Compare all pairs
        for i, ex1 in enumerate(exchanges):
            for ex2 in exchanges[i+1:]:
                price1, price2 = prices[ex1], prices[ex2]
                
                if price1 < price2:
                    buy_ex, buy_price = ex1, price1
                    sell_ex, sell_price = ex2, price2
                else:
                    buy_ex, buy_price = ex2, price2
                    sell_ex, sell_price = ex1, price1
                
                spread_pct = (sell_price - buy_price) / buy_price
                total_fees = self.fees[buy_ex] + self.fees[sell_ex]
                net_profit_pct = spread_pct - total_fees
                
                if net_profit_pct > 0.003:  # 0.3% minimum profit
                    opportunities.append(CryptoArbitrage(
                        symbol="BTC/USDT",
                        buy_exchange=buy_ex,
                        sell_exchange=sell_ex,
                        buy_price=buy_price,
                        sell_price=sell_price,
                        spread_pct=spread_pct,
                        net_profit_pct=net_profit_pct,
                        volume_available=10000,
                        timestamp=time.time()
                    ))
        
        return opportunities


class PolymarketAPI:
    """Polymarket API client"""
    
    def __init__(self, cache: FastCache):
        self.cache = cache
        self.base_url = "https://gamma-api.polymarket.com"
    
    def get_markets(self, limit: int = 100) -> List[Dict]:
        """Fetch active markets"""
        cache_key = f"poly_markets_{limit}"
        cached = self.cache.get(cache_key, ttl=10)
        
        if cached:
            return cached
        
        try:
            response = requests.get(
                f"{self.base_url}/markets",
                params={"limit": limit, "active": True},
                timeout=5,
                verify=False
            )
            
            if response.status_code == 200:
                data = response.json()
                self.cache.set(cache_key, data)
                return data
        except Exception as e:
            logger.debug(f"Polymarket API error: {e}")
        
        return []


class GodFetBot:
    """Ultra-optimized arbitrage and prediction market bot"""
    
    def __init__(self, config_path: str = 'config_optimized.json'):
        # Load config
        try:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        except FileNotFoundError:
            logger.warning(f"Config file {config_path} not found, using defaults")
            self.config = {
                'bot_settings': {
                    'check_interval_seconds': 10,
                    'autonomous_mode': False
                }
            }
        
        # Settings
        self.check_interval = self.config.get('bot_settings', {}).get('check_interval_seconds', 10)
        self.autonomous_crypto = self.config.get('bot_settings', {}).get('autonomous_mode', False)
        
        # Components
        self.cache = FastCache()
        self.tracker = PerformanceTracker()
        self.crypto_monitor = CryptoMonitor(self.cache)
        self.poly_api = PolymarketAPI(self.cache)
        
        # Performance metrics
        self.crypto_arbs_found = 0
        self.start_time = time.time()
        
        logger.info("🚀 GodFet Bot v3.0 (Sync Edition) initialized")
    
    def scan_markets(self) -> Tuple[List[Dict], List[CryptoArbitrage]]:
        """Scan all markets in parallel"""
        
        # Use ThreadPoolExecutor for parallel execution
        with ThreadPoolExecutor(max_workers=2) as executor:
            poly_future = executor.submit(self.poly_api.get_markets, 50)
            crypto_future = executor.submit(self.crypto_monitor.find_arbitrage)
            
            poly_markets = []
            crypto_arbs = []
            
            try:
                poly_markets = poly_future.result(timeout=5)
            except Exception as e:
                logger.debug(f"Polymarket error: {e}")
            
            try:
                crypto_arbs = crypto_future.result(timeout=5)
            except Exception as e:
                logger.debug(f"Crypto error: {e}")
        
        self.crypto_arbs_found += len(crypto_arbs)
        
        return poly_markets, crypto_arbs
    
    def display_opportunities(self, poly_markets: List[Dict], crypto_arbs: List[CryptoArbitrage]):
        """Display found opportunities"""
        
        logger.info("\n" + "="*70)
        logger.info(f"📊 SCAN COMPLETE - {datetime.now().strftime('%H:%M:%S')}")
        logger.info("="*70)
        
        # Crypto arbitrage
        if crypto_arbs:
            logger.info(f"\n💰 CRYPTO ARBITRAGE OPPORTUNITIES: {len(crypto_arbs)}")
            for i, arb in enumerate(crypto_arbs, 1):
                profit_on_1k = 1000 * arb.net_profit_pct
                logger.info(f"\n{i}. {arb.symbol}")
                logger.info(f"   Buy:  {arb.buy_exchange.upper():8} @ ${arb.buy_price:>10,.2f}")
                logger.info(f"   Sell: {arb.sell_exchange.upper():8} @ ${arb.sell_price:>10,.2f}")
                logger.info(f"   Spread: {arb.spread_pct*100:.3f}% | Net: {arb.net_profit_pct*100:.3f}%")
                logger.info(f"   💵 Profit on $1,000: ${profit_on_1k:.2f}")
                
                # Log it
                self.tracker.log_crypto_trade(arb, 1000, 'FOUND')
        
        # Polymarket markets
        if poly_markets:
            logger.info(f"\n📊 POLYMARKET MARKETS MONITORED: {len(poly_markets)}")
            # Show top 3 by volume
            sorted_markets = sorted(poly_markets, key=lambda x: float(x.get('volume', 0)), reverse=True)
            for i, market in enumerate(sorted_markets[:3], 1):
                title = market.get('question', 'Unknown')[:60]
                volume = float(market.get('volume', 0))
                logger.info(f"   {i}. {title} - Volume: ${volume:,.0f}")
        
        if not crypto_arbs:
            logger.info("\n😐 No crypto arbitrage opportunities found this cycle")
        
        # Stats
        uptime = time.time() - self.start_time
        logger.info(f"\n📈 Stats: {self.crypto_arbs_found} crypto arbs found | Uptime: {uptime:.0f}s")
    
    def run(self):
        """Main bot loop"""
        logger.info("\n" + "="*70)
        logger.info("🚀 GODFET BOT v3.0 - SYNC EDITION (NO SSL ISSUES)")
        logger.info("="*70)
        logger.info(f"⚡ Scan interval: {self.check_interval} seconds")
        logger.info(f"💰 Monitoring crypto arbitrage across 5 exchanges")
        logger.info(f"📊 Monitoring Polymarket for opportunities")
        logger.info("="*70 + "\n")
        
        cycle = 0
        
        try:
            while True:
                cycle += 1
                logger.info(f"\n🔍 Cycle #{cycle}")
                
                # Scan all markets
                poly_markets, crypto_arbs = self.scan_markets()
                
                # Display
                self.display_opportunities(poly_markets, crypto_arbs)
                
                # Wait for next cycle
                time.sleep(self.check_interval)
        
        except KeyboardInterrupt:
            logger.info("\n👋 Bot stopped by user")
            self.print_summary()
        except Exception as e:
            logger.error(f"❌ Error: {e}", exc_info=True)
    
    def print_summary(self):
        """Print summary statistics"""
        logger.info("\n" + "="*70)
        logger.info("📈 SESSION SUMMARY")
        logger.info("="*70)
        
        uptime = time.time() - self.start_time
        logger.info(f"Total runtime: {uptime:.0f} seconds ({uptime/60:.1f} minutes)")
        logger.info(f"Crypto arbitrage opportunities found: {self.crypto_arbs_found}")
        logger.info("="*70 + "\n")


if __name__ == "__main__":
    bot = GodFetBot('config_optimized.json')
    bot.run()
