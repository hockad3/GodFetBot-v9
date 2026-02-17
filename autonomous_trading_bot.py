"""
GODOFET BOT - AUTONOMOUS TRADING EDITION
========================================
Connects to Polymarket account and executes trades automatically
Optimized for $5 starting balance with aggressive speed settings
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
import os
from decimal import Decimal

# Suppress SSL warnings
warnings.filterwarnings('ignore', message='Unverified HTTPS request')

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('autonomous_bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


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


@dataclass
class PolymarketOpportunity:
    """Polymarket trading opportunity"""
    market_id: str
    condition_id: str
    title: str
    outcome: str  # YES or NO
    current_price: float
    target_price: float
    edge: float
    volume: float
    liquidity: float
    recommended_size: float
    timestamp: float


class FastCache:
    """Ultra-fast in-memory cache with TTL"""
    
    def __init__(self):
        self.cache = {}
        self.access_times = {}
    
    def get(self, key: str, ttl: int = 5) -> Optional[any]:  # Reduced to 5 seconds for speed
        if key in self.cache:
            if time.time() - self.access_times[key] < ttl:
                return self.cache[key]
            else:
                del self.cache[key]
                del self.access_times[key]
        return None
    
    def set(self, key: str, value: any):
        self.cache[key] = value
        self.access_times[key] = time.time()


class PerformanceTracker:
    """Track bot performance and trades"""
    
    def __init__(self, db_path='autonomous_trades.db'):
        self.db_path = db_path
        self.conn = sqlite3.connect(db_path)
        self._init_db()
    
    def _init_db(self):
        cursor = self.conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS polymarket_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL,
                market_id TEXT,
                title TEXT,
                outcome TEXT,
                price REAL,
                size REAL,
                edge REAL,
                status TEXT,
                profit REAL
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS crypto_opportunities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL,
                symbol TEXT,
                buy_exchange TEXT,
                sell_exchange TEXT,
                spread REAL,
                profit_potential REAL,
                executed INTEGER
            )
        ''')
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS balance_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL,
                balance REAL,
                pnl REAL
            )
        ''')
        
        self.conn.commit()
    
    def log_trade(self, trade: PolymarketOpportunity, size: float, status: str, profit: float = 0):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO polymarket_trades 
            (timestamp, market_id, title, outcome, price, size, edge, status, profit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            time.time(),
            trade.market_id,
            trade.title[:100],
            trade.outcome,
            trade.current_price,
            size,
            trade.edge,
            status,
            profit
        ))
        self.conn.commit()
    
    def log_balance(self, balance: float, pnl: float):
        cursor = self.conn.cursor()
        cursor.execute('''
            INSERT INTO balance_history (timestamp, balance, pnl)
            VALUES (?, ?, ?)
        ''', (time.time(), balance, pnl))
        self.conn.commit()
    
    def get_stats(self):
        cursor = self.conn.cursor()
        
        # Get trade stats
        cursor.execute('''
            SELECT 
                COUNT(*) as total_trades,
                SUM(CASE WHEN status = 'EXECUTED' THEN 1 ELSE 0 END) as executed,
                SUM(profit) as total_profit,
                AVG(edge) as avg_edge
            FROM polymarket_trades
        ''')
        
        stats = cursor.fetchone()
        return {
            'total_trades': stats[0] or 0,
            'executed': stats[1] or 0,
            'total_profit': stats[2] or 0,
            'avg_edge': stats[3] or 0
        }


class PolymarketTrader:
    """
    Polymarket trading interface
    Handles authentication and trade execution
    """
    
    def __init__(self, private_key: str, balance: float = 5.0):
        self.private_key = private_key
        self.balance = balance
        self.initial_balance = balance
        
        # API endpoints
        self.clob_api = "https://clob.polymarket.com"
        self.gamma_api = "https://gamma-api.polymarket.com"
        
        # Position tracking
        self.active_positions = []
        self.max_positions = 3  # Max 3 concurrent positions with $5 balance
        
        # Risk management for $5 account
        self.max_bet_size = 1.5  # Max $1.50 per trade (30% of balance)
        self.min_bet_size = 0.25  # Min $0.25 per trade
        self.min_edge = 2.0  # 2% minimum edge (aggressive)
        
        logger.info(f"💰 Polymarket Trader initialized with ${balance:.2f} balance")
        logger.info(f"📊 Risk limits: ${self.min_bet_size:.2f} - ${self.max_bet_size:.2f} per trade")
    
    def get_markets(self, limit: int = 50) -> List[Dict]:
        """Fetch active markets"""
        try:
            response = requests.get(
                f"{self.gamma_api}/markets",
                params={"limit": limit, "active": True},
                timeout=3,
                verify=False
            )
            
            if response.status_code == 200:
                return response.json()
        except Exception as e:
            logger.debug(f"Error fetching markets: {e}")
        
        return []
    
    def analyze_market(self, market: Dict) -> Optional[PolymarketOpportunity]:
        """
        Analyze a market for trading opportunities
        This is simplified - in production you'd compare with external odds
        """
        try:
            market_id = market.get('id')
            condition_id = market.get('conditionId')
            title = market.get('question', '')
            volume = float(market.get('volume', 0))
            liquidity = float(market.get('liquidity', 0))
            
            # Skip low volume markets
            if volume < 100:
                return None
            
            outcomes = market.get('outcomes', [])
            if len(outcomes) < 2:
                return None
            
            # Get YES price
            yes_outcome = outcomes[0]
            yes_price = float(yes_outcome.get('price', 0))
            
            if yes_price <= 0.05 or yes_price >= 0.95:
                return None  # Skip extreme probabilities
            
            # Simple edge detection: look for mispriced markets
            # In production, you'd compare with external odds/models
            
            # For demo: Look for markets around 50-50 (high uncertainty = opportunity)
            uncertainty = abs(yes_price - 0.5)
            
            # If price is close to 50%, there might be value
            if uncertainty < 0.15:  # Within 35-65% range
                # Estimate edge based on volume and liquidity
                edge = (liquidity / max(volume, 1)) * 5  # Simplified edge calculation
                
                if edge >= self.min_edge:
                    # Calculate recommended bet size using Kelly-like approach
                    kelly_fraction = 0.25  # Conservative 25% Kelly
                    bet_size = (edge / 100) * self.balance * kelly_fraction
                    bet_size = max(self.min_bet_size, min(bet_size, self.max_bet_size))
                    
                    # Decide YES or NO based on price
                    outcome = "YES" if yes_price < 0.5 else "NO"
                    target_price = yes_price if outcome == "YES" else (1 - yes_price)
                    
                    return PolymarketOpportunity(
                        market_id=market_id,
                        condition_id=condition_id,
                        title=title,
                        outcome=outcome,
                        current_price=yes_price,
                        target_price=target_price,
                        edge=edge,
                        volume=volume,
                        liquidity=liquidity,
                        recommended_size=bet_size,
                        timestamp=time.time()
                    )
        
        except Exception as e:
            logger.debug(f"Error analyzing market: {e}")
        
        return None
    
    def can_trade(self) -> bool:
        """Check if we can open a new position"""
        return len(self.active_positions) < self.max_positions and self.balance >= self.min_bet_size
    
    def execute_trade(self, opportunity: PolymarketOpportunity) -> Dict:
        """
        Execute a trade on Polymarket
        
        NOTE: This is a SIMULATION for safety. To enable real trading:
        1. Install py-clob-client: pip install py-clob-client
        2. Add your private key to config
        3. Uncomment the real execution code below
        4. Test with small amounts first!
        """
        
        if not self.can_trade():
            logger.warning("⚠️  Cannot trade - max positions reached or insufficient balance")
            return {'status': 'REJECTED', 'reason': 'No capacity'}
        
        # Calculate actual bet size based on current balance
        bet_size = min(opportunity.recommended_size, self.balance * 0.3)
        bet_size = max(self.min_bet_size, bet_size)
        
        if bet_size > self.balance:
            logger.warning(f"⚠️  Insufficient balance: ${self.balance:.2f} < ${bet_size:.2f}")
            return {'status': 'REJECTED', 'reason': 'Insufficient balance'}
        
        logger.info("\n" + "="*70)
        logger.info("🎯 EXECUTING TRADE")
        logger.info("="*70)
        logger.info(f"Market: {opportunity.title[:60]}")
        logger.info(f"Outcome: {opportunity.outcome}")
        logger.info(f"Price: {opportunity.current_price:.2%}")
        logger.info(f"Edge: {opportunity.edge:.2f}%")
        logger.info(f"Size: ${bet_size:.2f}")
        logger.info(f"Expected profit: ${bet_size * (opportunity.edge / 100):.2f}")
        logger.info("="*70)
        
        # SIMULATION MODE (safe for testing)
        logger.warning("⚠️  SIMULATION MODE - Trade not executed")
        logger.warning("📝 To enable real trading:")
        logger.warning("   1. pip install py-clob-client")
        logger.warning("   2. Add your private key to config")
        logger.warning("   3. Set autonomous_mode: true")
        logger.warning("   4. Uncomment execution code below")
        
        # Update balance (simulation)
        self.balance -= bet_size
        
        # Add to positions
        position = {
            'opportunity': opportunity,
            'size': bet_size,
            'entry_time': time.time(),
            'entry_price': opportunity.current_price
        }
        self.active_positions.append(position)
        
        result = {
            'status': 'SIMULATED',
            'size': bet_size,
            'market_id': opportunity.market_id,
            'outcome': opportunity.outcome,
            'price': opportunity.current_price
        }
        
        # REAL EXECUTION CODE (uncomment when ready)
        """
        try:
            from py_clob_client.client import ClobClient
            from py_clob_client.constants import POLYGON
            
            # Initialize client
            client = ClobClient(
                host="https://clob.polymarket.com",
                key=self.private_key,
                chain_id=POLYGON
            )
            
            # Place order
            order = client.create_market_order(
                token_id=opportunity.condition_id,
                side="BUY" if opportunity.outcome == "YES" else "SELL",
                amount=bet_size
            )
            
            logger.info(f"✅ Order placed: {order}")
            
            result = {
                'status': 'EXECUTED',
                'order_id': order.get('id'),
                'size': bet_size,
                'market_id': opportunity.market_id
            }
            
        except Exception as e:
            logger.error(f"❌ Execution error: {e}")
            result = {
                'status': 'FAILED',
                'error': str(e)
            }
        """
        
        return result


class CryptoMonitor:
    """Crypto arbitrage monitor (same as before)"""
    
    def __init__(self, cache: FastCache):
        self.cache = cache
        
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
        cache_key = f"btc_{exchange}"
        cached = self.cache.get(cache_key, ttl=2)
        
        if cached:
            return cached
        
        url = self.exchanges.get(exchange)
        if not url:
            return None
        
        try:
            response = requests.get(url, timeout=2, verify=False)  # Faster timeout
            
            if response.status_code == 200:
                data = response.json()
                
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
            logger.debug(f"Error fetching {exchange}: {e}")
        
        return None
    
    def find_arbitrage(self) -> List[CryptoArbitrage]:
        prices = {}
        
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_exchange = {
                executor.submit(self.get_btc_price, ex): ex 
                for ex in self.exchanges.keys()
            }
            
            for future in as_completed(future_to_exchange):
                exchange = future_to_exchange[future]
                try:
                    price = future.result(timeout=2)
                    if price:
                        prices[exchange] = price
                except:
                    pass
        
        if len(prices) < 2:
            return []
        
        opportunities = []
        exchanges = list(prices.keys())
        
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
                
                if net_profit_pct > 0.002:  # Lower threshold to 0.2%
                    opportunities.append(CryptoArbitrage(
                        symbol="BTC/USDT",
                        buy_exchange=buy_ex,
                        sell_exchange=sell_ex,
                        buy_price=buy_price,
                        sell_price=sell_price,
                        spread_pct=spread_pct,
                        net_profit_pct=net_profit_pct,
                        volume_available=5000,  # Lower for small account
                        timestamp=time.time()
                    ))
        
        return opportunities


class AutonomousBot:
    """
    Fully autonomous trading bot
    Scans markets, finds opportunities, and executes trades automatically
    """
    
    def __init__(self, config_path: str = 'autonomous_config.json'):
        # Load config
        try:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
        except FileNotFoundError:
            logger.error(f"❌ Config file {config_path} not found!")
            logger.error("Creating default config...")
            self.config = self._create_default_config()
            with open(config_path, 'w') as f:
                json.dump(self.config, f, indent=4)
            logger.info(f"✅ Created {config_path} - please edit it with your settings")
        
        # Settings
        self.check_interval = self.config.get('bot_settings', {}).get('check_interval_seconds', 5)
        self.auto_trade = self.config.get('bot_settings', {}).get('auto_trade_enabled', False)
        self.balance = self.config.get('bot_settings', {}).get('balance', 5.0)
        private_key = self.config.get('polymarket', {}).get('private_key', '')
        
        # Components
        self.cache = FastCache()
        self.tracker = PerformanceTracker()
        self.crypto_monitor = CryptoMonitor(self.cache)
        self.poly_trader = PolymarketTrader(private_key, self.balance)
        
        # Stats
        self.cycles = 0
        self.opportunities_found = 0
        self.trades_executed = 0
        self.start_time = time.time()
        
        logger.info("🤖 AUTONOMOUS BOT INITIALIZED")
        logger.info(f"⚡ Scan interval: {self.check_interval} seconds (FAST MODE)")
        logger.info(f"💰 Balance: ${self.balance:.2f}")
        logger.info(f"🎯 Auto-trading: {'ENABLED' if self.auto_trade else 'DISABLED (SIMULATION)'}")
    
    def _create_default_config(self):
        return {
            "polymarket": {
                "private_key": "",
                "note": "Add your Polymarket private key here for real trading"
            },
            "bot_settings": {
                "balance": 5.0,
                "check_interval_seconds": 5,
                "auto_trade_enabled": False,
                "min_edge_percent": 2.0,
                "max_bet_size": 1.5,
                "min_bet_size": 0.25,
                "max_concurrent_positions": 3
            },
            "risk_management": {
                "stop_loss_percent": 20,
                "take_profit_percent": 10,
                "max_daily_loss": 2.0
            }
        }
    
    def scan_and_trade(self):
        """Main trading logic"""
        
        # Scan Polymarket
        opportunities = []
        
        with ThreadPoolExecutor(max_workers=2) as executor:
            # Fetch markets
            markets_future = executor.submit(self.poly_trader.get_markets, 30)  # Reduced to 30 for speed
            crypto_future = executor.submit(self.crypto_monitor.find_arbitrage)
            
            try:
                markets = markets_future.result(timeout=3)
                
                # Analyze markets in parallel
                if markets:
                    analyze_futures = [
                        executor.submit(self.poly_trader.analyze_market, m) 
                        for m in markets[:20]  # Only analyze top 20 for speed
                    ]
                    
                    for future in as_completed(analyze_futures, timeout=2):
                        try:
                            opp = future.result()
                            if opp:
                                opportunities.append(opp)
                        except:
                            pass
            except:
                pass
            
            # Get crypto arbs
            try:
                crypto_arbs = crypto_future.result(timeout=2)
            except:
                crypto_arbs = []
        
        # Sort by edge
        opportunities.sort(key=lambda x: x.edge, reverse=True)
        
        return opportunities, crypto_arbs
    
    def display_status(self, opportunities: List, crypto_arbs: List):
        """Display current status"""
        
        logger.info("\n" + "="*70)
        logger.info(f"⚡ Cycle #{self.cycles} - {datetime.now().strftime('%H:%M:%S')}")
        logger.info("="*70)
        logger.info(f"💰 Balance: ${self.poly_trader.balance:.2f} (Start: ${self.poly_trader.initial_balance:.2f})")
        logger.info(f"📊 Active positions: {len(self.poly_trader.active_positions)}/{self.poly_trader.max_positions}")
        
        if opportunities:
            logger.info(f"\n🎯 POLYMARKET OPPORTUNITIES: {len(opportunities)}")
            for i, opp in enumerate(opportunities[:3], 1):
                logger.info(f"\n{i}. {opp.title[:55]}")
                logger.info(f"   {opp.outcome} @ {opp.current_price:.2%} | Edge: {opp.edge:.2f}%")
                logger.info(f"   Size: ${opp.recommended_size:.2f} | Profit: ${opp.recommended_size * opp.edge / 100:.2f}")
        
        if crypto_arbs:
            logger.info(f"\n💰 CRYPTO ARBITRAGE: {len(crypto_arbs)}")
            for arb in crypto_arbs[:2]:
                profit = 5 * arb.net_profit_pct
                logger.info(f"   {arb.buy_exchange} → {arb.sell_exchange}: {arb.net_profit_pct*100:.3f}% (${profit:.2f} on $5)")
        
        if not opportunities and not crypto_arbs:
            logger.info("\n⏳ No opportunities found")
    
    def run(self):
        """Main bot loop"""
        logger.info("\n" + "="*70)
        logger.info("🚀 AUTONOMOUS TRADING BOT - ULTRA FAST MODE")
        logger.info("="*70)
        logger.info("Press Ctrl+C to stop\n")
        
        try:
            while True:
                self.cycles += 1
                
                # Scan markets
                opportunities, crypto_arbs = self.scan_and_trade()
                
                # Execute best trade if auto-trading enabled
                if self.auto_trade and opportunities and self.poly_trader.can_trade():
                    best_opp = opportunities[0]
                    result = self.poly_trader.execute_trade(best_opp)
                    
                    self.tracker.log_trade(best_opp, result.get('size', 0), result['status'])
                    
                    if result['status'] in ['EXECUTED', 'SIMULATED']:
                        self.trades_executed += 1
                
                # Display
                self.display_status(opportunities, crypto_arbs)
                
                # Update balance in tracker
                pnl = self.poly_trader.balance - self.poly_trader.initial_balance
                self.tracker.log_balance(self.poly_trader.balance, pnl)
                
                # Wait
                time.sleep(self.check_interval)
        
        except KeyboardInterrupt:
            logger.info("\n👋 Bot stopped")
            self.print_summary()
    
    def print_summary(self):
        logger.info("\n" + "="*70)
        logger.info("📊 SESSION SUMMARY")
        logger.info("="*70)
        
        stats = self.tracker.get_stats()
        runtime = time.time() - self.start_time
        
        logger.info(f"Runtime: {runtime:.0f}s ({runtime/60:.1f} min)")
        logger.info(f"Cycles: {self.cycles}")
        logger.info(f"Trades executed: {stats['executed']}")
        logger.info(f"Total opportunities found: {stats['total_trades']}")
        logger.info(f"Avg edge: {stats['avg_edge']:.2f}%")
        
        final_balance = self.poly_trader.balance
        pnl = final_balance - self.poly_trader.initial_balance
        roi = (pnl / self.poly_trader.initial_balance) * 100
        
        logger.info(f"\n💰 BALANCE:")
        logger.info(f"   Start: ${self.poly_trader.initial_balance:.2f}")
        logger.info(f"   Final: ${final_balance:.2f}")
        logger.info(f"   P&L: ${pnl:+.2f} ({roi:+.1f}%)")
        logger.info("="*70 + "\n")


if __name__ == "__main__":
    bot = AutonomousBot('autonomous_config.json')
    bot.run()
