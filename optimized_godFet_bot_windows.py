"""
GODOFET BOT - WINDOWS COMPATIBLE v3.0
=====================================
Fixed SSL issues for Windows
"""

import asyncio
import ssl
import certifi
import aiohttp
import time
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from collections import deque
import sqlite3
from dataclasses import dataclass
from enum import Enum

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
class Opportunity:
    """Data class for trading opportunities"""
    market_id: str
    title: str
    market_type: MarketType
    polymarket_prob: float
    external_prob: float
    edge: float
    confidence: float
    volume: float
    liquidity: float
    sources: List[str]
    timestamp: float
    bet_direction: str = "YES"
    recommended_size: float = 0.0
    
    def __post_init__(self):
        self.score = self.confidence * abs(self.edge)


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
    
    def clear_old(self, max_age: int = 300):
        """Clear entries older than max_age"""
        now = time.time()
        to_delete = [k for k, v in self.access_times.items() if now - v > max_age]
        for k in to_delete:
            del self.cache[k]
            del self.access_times[k]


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
            CREATE TABLE IF NOT EXISTS opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL,
                market_type TEXT,
                market_id TEXT,
                edge REAL,
                confidence REAL,
                action TEXT,
                result TEXT,
                profit REAL
            )
        ''')
        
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
    
    def log_opportunity(self, opp: Opportunity, action: str):
        """Log an opportunity"""
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO opportunities 
            (timestamp, market_type, market_id, edge, confidence, action)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            time.time(),
            opp.market_type.value,
            opp.market_id,
            opp.edge,
            opp.confidence,
            action
        ))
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


def create_ssl_context():
    """Create SSL context that works on Windows"""
    try:
        # Try to use certifi certificates
        import certifi
        ssl_context = ssl.create_default_context(cafile=certifi.where())
    except:
        # Fallback: disable SSL verification (not recommended for production)
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
    
    return ssl_context


class AsyncPolymarketAPI:
    """Async Polymarket API client"""
    
    def __init__(self, session: aiohttp.ClientSession, cache: FastCache):
        self.session = session
        self.cache = cache
        self.base_url = "https://gamma-api.polymarket.com"
    
    async def get_markets(self, limit: int = 100) -> List[Dict]:
        """Fetch active markets asynchronously"""
        cache_key = f"poly_markets_{limit}"
        cached = self.cache.get(cache_key, ttl=10)
        
        if cached:
            return cached
        
        try:
            async with self.session.get(
                f"{self.base_url}/markets",
                params={"limit": limit, "active": True},
                timeout=aiohttp.ClientTimeout(total=5)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    self.cache.set(cache_key, data)
                    return data
        except Exception as e:
            logger.debug(f"Polymarket API error: {e}")
        
        return []


class AsyncCryptoMonitor:
    """Async crypto exchange monitor for arbitrage"""
    
    def __init__(self, session: aiohttp.ClientSession, cache: FastCache):
        self.session = session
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
    
    async def get_btc_price(self, exchange: str) -> Optional[float]:
        """Get BTC price from specific exchange"""
        cache_key = f"btc_{exchange}"
        cached = self.cache.get(cache_key, ttl=2)
        
        if cached:
            return cached
        
        url = self.exchanges.get(exchange)
        if not url:
            return None
        
        try:
            async with self.session.get(url, timeout=aiohttp.ClientTimeout(total=3)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    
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
    
    async def find_arbitrage(self) -> List[CryptoArbitrage]:
        """Find crypto arbitrage opportunities across exchanges"""
        # Fetch all prices concurrently
        tasks = [self.get_btc_price(ex) for ex in self.exchanges.keys()]
        prices_list = await asyncio.gather(*tasks)
        
        # Create price dict
        prices = {ex: price for ex, price in zip(self.exchanges.keys(), prices_list) if price}
        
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
                
                if net_profit_pct > 0.003:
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
                    'min_edge_percent': 3.0,
                    'max_bet_pct': 0.05,
                    'check_interval_seconds': 10,
                    'autonomous_mode': False
                }
            }
        
        # Settings
        self.min_edge = self.config.get('bot_settings', {}).get('min_edge_percent', 3.0)
        self.max_bet_pct = self.config.get('bot_settings', {}).get('max_bet_pct', 0.05)
        self.check_interval = self.config.get('bot_settings', {}).get('check_interval_seconds', 10)
        self.autonomous_crypto = self.config.get('bot_settings', {}).get('autonomous_mode', False)
        
        # Components
        self.cache = FastCache()
        self.tracker = PerformanceTracker()
        
        # Session will be created in async context
        self.session = None
        
        # Performance metrics
        self.opportunities_found = 0
        self.crypto_arbs_found = 0
        self.start_time = time.time()
        
        logger.info("🚀 GodFet Bot v3.0 (Windows Edition) initialized")
    
    async def __aenter__(self):
        """Async context manager entry"""
        # Create SSL context for Windows
        ssl_context = create_ssl_context()
        
        # Create connector with SSL context
        connector = aiohttp.TCPConnector(
            limit=50,
            ssl=ssl_context
        )
        
        self.session = aiohttp.ClientSession(
            connector=connector,
            timeout=aiohttp.ClientTimeout(total=10)
        )
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        if self.session:
            await self.session.close()
    
    async def scan_all_markets(self) -> Tuple[List[Opportunity], List[CryptoArbitrage]]:
        """Scan all markets concurrently"""
        
        # Initialize API clients
        poly_api = AsyncPolymarketAPI(self.session, self.cache)
        crypto_monitor = AsyncCryptoMonitor(self.session, self.cache)
        
        # Run all scans concurrently
        poly_task = poly_api.get_markets(limit=100)
        crypto_task = crypto_monitor.find_arbitrage()
        
        poly_markets, crypto_arbs = await asyncio.gather(
            poly_task,
            crypto_task,
            return_exceptions=True
        )
        
        # Handle exceptions
        if isinstance(poly_markets, Exception):
            logger.error(f"Polymarket error: {poly_markets}")
            poly_markets = []
        
        if isinstance(crypto_arbs, Exception):
            logger.error(f"Crypto error: {crypto_arbs}")
            crypto_arbs = []
        
        # For now, just analyze crypto (Polymarket analysis needs external odds APIs)
        opportunities = []
        
        self.opportunities_found += len(opportunities)
        self.crypto_arbs_found += len(crypto_arbs)
        
        return opportunities, crypto_arbs
    
    def display_opportunities(self, opportunities: List[Opportunity], crypto_arbs: List[CryptoArbitrage]):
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
        
        if not opportunities and not crypto_arbs:
            logger.info("\n😐 No crypto arbitrage opportunities found this cycle")
        
        # Stats
        uptime = time.time() - self.start_time
        logger.info(f"\n📈 Stats: {self.crypto_arbs_found} crypto arbs found | Uptime: {uptime:.0f}s")
    
    async def run(self):
        """Main bot loop"""
        logger.info("\n" + "="*70)
        logger.info("🚀 GODFET BOT v3.0 - WINDOWS EDITION")
        logger.info("="*70)
        logger.info(f"⚡ Scan interval: {self.check_interval} seconds")
        logger.info(f"💰 Monitoring crypto arbitrage across 5 exchanges")
        logger.info("="*70 + "\n")
        
        cycle = 0
        
        try:
            while True:
                cycle += 1
                logger.info(f"\n🔍 Cycle #{cycle}")
                
                # Scan all markets
                opportunities, crypto_arbs = await self.scan_all_markets()
                
                # Display
                self.display_opportunities(opportunities, crypto_arbs)
                
                # Log crypto arbitrage
                for arb in crypto_arbs:
                    self.tracker.log_crypto_trade(arb, 1000, 'FOUND')
                
                # Cleanup cache
                if cycle % 10 == 0:
                    self.cache.clear_old()
                
                # Wait for next cycle
                await asyncio.sleep(self.check_interval)
        
        except KeyboardInterrupt:
            logger.info("\n👋 Bot stopped by user")
        except Exception as e:
            logger.error(f"❌ Error: {e}", exc_info=True)


async def main():
    """Main entry point"""
    async with GodFetBot('config_optimized.json') as bot:
        await bot.run()


if __name__ == "__main__":
    # Windows-specific event loop policy
    if hasattr(asyncio, 'WindowsSelectorEventLoopPolicy'):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    asyncio.run(main())
