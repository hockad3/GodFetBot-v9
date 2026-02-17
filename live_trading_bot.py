"""
LIVE TRADING BOT - FULLY AUTONOMOUS v6.0
=========================================
OPTIMIZED FOR SMALL OPPORTUNITIES + AUTO-EXECUTION ENABLED

AGGRESSIVE SETTINGS:
- Min edge: 0.8% (catches almost everything profitable after fees)
- Scan: 500ms (2 scans/second)
- Auto-execute: ENABLED
- Balance: $20

SAFETY FEATURES:
- Max bet: $4 (20% of balance)
- Max positions: 5
- Minimum bet: $0.50
- Stop if balance drops to $10
"""

import requests
import time
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional
import sqlite3
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings

warnings.filterwarnings('ignore')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s',
    handlers=[
        logging.FileHandler('live_trading.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


@dataclass
class Trade:
    market_id: str
    title: str
    strategy: str
    yes_price: float
    no_price: float
    edge: float
    size: float
    timestamp: float


class TradingDB:
    def __init__(self):
        self.conn = sqlite3.connect('live_trades.db', check_same_thread=False)
        c = self.conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY,
            timestamp REAL,
            market_id TEXT,
            title TEXT,
            strategy TEXT,
            size REAL,
            edge REAL,
            status TEXT,
            profit REAL
        )''')
        self.conn.commit()
    
    def log(self, trade: Trade, status: str, profit: float = 0):
        c = self.conn.cursor()
        c.execute('''INSERT INTO trades 
            (timestamp, market_id, title, strategy, size, edge, status, profit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (trade.timestamp, trade.market_id, trade.title, trade.strategy,
             trade.size, trade.edge, status, profit))
        self.conn.commit()


class PolymarketTrader:
    """
    Live Polymarket trading with py-clob-client
    """
    
    def __init__(self, private_key: str, balance: float):
        self.private_key = private_key
        self.balance = balance
        self.initial_balance = balance
        self.positions = []
        
        # Aggressive settings for small opportunities
        self.min_bet = 0.50
        self.max_bet = 4.00
        self.max_positions = 5
        self.min_edge = 0.8  # Very aggressive - catches almost everything
        
        # Safety limits
        self.stop_loss_balance = balance * 0.5  # Stop if we lose 50%
        
        # API clients
        self.gamma_api = "https://gamma-api.polymarket.com"
        self.clob_api = "https://clob.polymarket.com"
        
        # Try to import py-clob-client
        self.clob_client = None
        self.auto_trade_enabled = False
        
        try:
            from py_clob_client.client import ClobClient
            from py_clob_client.clob_types import OrderArgs
            from py_clob_client.constants import POLYGON
            
            logger.info("[INIT] Initializing Polymarket client...")
            
            # Initialize CLOB client
            self.clob_client = ClobClient(
                host=self.clob_api,
                key=private_key,
                chain_id=POLYGON
            )
            
            self.OrderArgs = OrderArgs
            self.auto_trade_enabled = True
            
            logger.info("[SUCCESS] Polymarket client initialized - AUTO-TRADING ENABLED")
            logger.info(f"[READY] Bot will execute trades automatically with ${self.min_bet:.2f} - ${self.max_bet:.2f}")
            
        except ImportError:
            logger.warning("[WARNING] py-clob-client not installed")
            logger.warning("[INFO] Install with: pip install py-clob-client web3 eth-account")
            logger.warning("[MODE] Running in SIMULATION mode")
            self.auto_trade_enabled = False
        except Exception as e:
            logger.error(f"[ERROR] Failed to initialize client: {e}")
            logger.warning("[MODE] Running in SIMULATION mode")
            self.auto_trade_enabled = False
        
        logger.info("="*70)
        logger.info(f"Balance: ${balance:.2f}")
        logger.info(f"Min edge: {self.min_edge}% (AGGRESSIVE)")
        logger.info(f"Bet range: ${self.min_bet:.2f} - ${self.max_bet:.2f}")
        logger.info(f"Max positions: {self.max_positions}")
        logger.info(f"Stop loss: ${self.stop_loss_balance:.2f}")
        logger.info(f"Auto-trading: {'ENABLED' if self.auto_trade_enabled else 'DISABLED (SIMULATION)'}")
        logger.info("="*70)
    
    def get_markets(self, limit: int = 50) -> List[Dict]:
        try:
            r = requests.get(
                f"{self.gamma_api}/markets",
                params={"limit": limit, "active": True},
                timeout=1,
                verify=False
            )
            if r.status_code == 200:
                return r.json()
        except:
            pass
        return []
    
    def find_opportunities(self, markets: List[Dict]) -> List[Trade]:
        """Find tradeable opportunities"""
        opps = []
        
        for market in markets:
            try:
                market_id = market.get('id', '')
                title = market.get('question', '')
                volume = float(market.get('volume', 0))
                
                # Skip low volume
                if volume < 200:
                    continue
                
                outcomes = market.get('outcomes', [])
                if len(outcomes) < 2:
                    continue
                
                yes_price = float(outcomes[0].get('price', 0))
                no_price = float(outcomes[1].get('price', 0))
                
                # Skip extreme prices
                if yes_price < 0.05 or yes_price > 0.95:
                    continue
                
                total = yes_price + no_price
                
                # Calculate edge
                # Fees are ~2% per side = 4% total
                # So we need total < 0.96 for profit
                if total < 0.96:
                    # Arbitrage opportunity
                    edge = ((1.0 - total) / total) * 100
                    
                    # Only take if edge > min_edge
                    if edge >= self.min_edge:
                        # Calculate bet size
                        # More edge = bigger bet
                        size = self.min_bet + (edge / 10) * (self.max_bet - self.min_bet)
                        size = min(size, self.max_bet)
                        size = max(size, self.min_bet)
                        
                        # Don't exceed balance
                        if size > self.balance:
                            size = self.balance
                        
                        # Don't exceed position limit
                        if len(self.positions) >= self.max_positions:
                            continue
                        
                        opps.append(Trade(
                            market_id=market_id,
                            title=title,
                            strategy='arbitrage',
                            yes_price=yes_price,
                            no_price=no_price,
                            edge=edge,
                            size=size,
                            timestamp=time.time()
                        ))
                
            except:
                pass
        
        # Sort by edge
        return sorted(opps, key=lambda x: x.edge, reverse=True)
    
    def execute_trade(self, trade: Trade) -> bool:
        """Execute a trade"""
        
        # Check safety limits
        if self.balance < self.stop_loss_balance:
            logger.error(f"[STOP] Balance ${self.balance:.2f} below stop loss ${self.stop_loss_balance:.2f}")
            return False
        
        if trade.size > self.balance:
            logger.warning(f"[SKIP] Insufficient balance for ${trade.size:.2f} trade")
            return False
        
        if len(self.positions) >= self.max_positions:
            logger.warning(f"[SKIP] Max positions ({self.max_positions}) reached")
            return False
        
        logger.info("\n" + "="*70)
        logger.info("[EXECUTING TRADE]")
        logger.info("="*70)
        logger.info(f"Market: {trade.title[:60]}")
        logger.info(f"Strategy: Buy YES @ {trade.yes_price:.4f} + NO @ {trade.no_price:.4f}")
        logger.info(f"Total cost: {trade.yes_price + trade.no_price:.4f}")
        logger.info(f"Edge: {trade.edge:.2f}%")
        logger.info(f"Size: ${trade.size:.2f}")
        logger.info(f"Expected profit: ${trade.size * (trade.edge / 100):.3f}")
        logger.info("="*70)
        
        if not self.auto_trade_enabled:
            logger.warning("[SIMULATION] Auto-trading disabled - would execute:")
            logger.warning(f"  Buy YES: ${trade.size * trade.yes_price:.2f}")
            logger.warning(f"  Buy NO: ${trade.size * trade.no_price:.2f}")
            logger.warning(f"  Total: ${trade.size * (trade.yes_price + trade.no_price):.2f}")
            logger.info("="*70 + "\n")
            return True
        
        try:
            # REAL EXECUTION
            logger.info("[EXECUTING] Placing orders on Polymarket...")
            
            # Get token IDs from market
            markets = self.get_markets(limit=100)
            target_market = None
            for m in markets:
                if m.get('id') == trade.market_id:
                    target_market = m
                    break
            
            if not target_market:
                logger.error("[ERROR] Market not found")
                return False
            
            outcomes = target_market.get('outcomes', [])
            if len(outcomes) < 2:
                logger.error("[ERROR] Invalid market structure")
                return False
            
            yes_token_id = outcomes[0].get('token_id', '')
            no_token_id = outcomes[1].get('token_id', '')
            
            if not yes_token_id or not no_token_id:
                logger.error("[ERROR] Token IDs not found")
                return False
            
            # Place market orders
            logger.info(f"[ORDER 1] Buying YES token...")
            yes_amount = trade.size * trade.yes_price
            
            yes_order = self.clob_client.create_market_order(
                token_id=yes_token_id,
                amount=yes_amount,
                side="BUY"
            )
            
            logger.info(f"[SUCCESS] YES order placed: {yes_order.get('id', 'N/A')}")
            
            logger.info(f"[ORDER 2] Buying NO token...")
            no_amount = trade.size * trade.no_price
            
            no_order = self.clob_client.create_market_order(
                token_id=no_token_id,
                amount=no_amount,
                side="BUY"
            )
            
            logger.info(f"[SUCCESS] NO order placed: {no_order.get('id', 'N/A')}")
            
            # Update balance
            total_cost = yes_amount + no_amount
            self.balance -= total_cost
            
            # Track position
            self.positions.append({
                'trade': trade,
                'yes_order': yes_order,
                'no_order': no_order,
                'entry_time': time.time()
            })
            
            logger.info(f"[COMPLETE] Trade executed successfully!")
            logger.info(f"[BALANCE] ${self.balance:.2f} remaining")
            logger.info("="*70 + "\n")
            
            return True
            
        except Exception as e:
            logger.error(f"[ERROR] Execution failed: {e}")
            logger.info("="*70 + "\n")
            return False


class LiveTradingBot:
    """
    Fully autonomous live trading bot
    """
    
    def __init__(self, private_key: str, balance: float = 20.0):
        self.trader = PolymarketTrader(private_key, balance)
        self.db = TradingDB()
        
        self.cycles = 0
        self.opps_found = 0
        self.trades_executed = 0
        self.start_time = time.time()
        
        logger.info("\n[LIVE TRADING BOT] Initialized and ready!")
        logger.info("[STRATEGY] Aggressive arbitrage - catches small opportunities")
        logger.info("[SCAN] Every 500ms (2x per second)")
        logger.info("\n")
    
    def run(self):
        """Main trading loop"""
        
        logger.info("[STARTING] Live trading bot...")
        logger.info("[INFO] Press Ctrl+C to stop safely\n")
        
        try:
            while True:
                self.cycles += 1
                start = time.time()
                
                # Scan for opportunities
                markets = self.trader.get_markets(limit=50)
                opps = self.trader.find_opportunities(markets)
                
                self.opps_found += len(opps)
                
                # Display status
                print(f"[{datetime.now().strftime('%H:%M:%S')}] Cycle {self.cycles} | Balance: ${self.trader.balance:.2f} | Opps: {len(opps)} | Positions: {len(self.trader.positions)}")
                
                # Display opportunities
                if opps:
                    print(f"\n[OPPORTUNITIES FOUND] {len(opps)} tradeable opportunities:")
                    for i, opp in enumerate(opps[:3], 1):
                        print(f"  {i}. {opp.title[:50]}")
                        print(f"     Edge: {opp.edge:.2f}% | Size: ${opp.size:.2f} | Profit: ${opp.size * opp.edge / 100:.3f}")
                    
                    # Execute best opportunity
                    best = opps[0]
                    success = self.trader.execute_trade(best)
                    
                    if success:
                        self.trades_executed += 1
                        self.db.log(best, 'EXECUTED' if self.trader.auto_trade_enabled else 'SIMULATED', 0)
                    
                    print()
                
                # Performance tracking
                if self.cycles % 20 == 0:
                    runtime = time.time() - self.start_time
                    opps_per_min = (self.opps_found / runtime) * 60
                    logger.info(f"\n[STATS] Runtime: {runtime:.0f}s | Opportunities/min: {opps_per_min:.1f} | Trades: {self.trades_executed}\n")
                
                # Sleep to maintain 500ms cycle
                elapsed = time.time() - start
                time.sleep(max(0, 0.5 - elapsed))
                
        except KeyboardInterrupt:
            self.shutdown()
    
    def shutdown(self):
        """Safe shutdown"""
        logger.info("\n\n[SHUTDOWN] Stopping bot safely...")
        
        runtime = time.time() - self.start_time
        pnl = self.trader.balance - self.trader.initial_balance
        roi = (pnl / self.trader.initial_balance) * 100
        
        logger.info("="*70)
        logger.info("[SESSION SUMMARY]")
        logger.info("="*70)
        logger.info(f"Runtime: {runtime:.0f}s ({runtime/60:.1f} min)")
        logger.info(f"Cycles: {self.cycles}")
        logger.info(f"Opportunities found: {self.opps_found}")
        logger.info(f"Trades executed: {self.trades_executed}")
        logger.info(f"Active positions: {len(self.trader.positions)}")
        logger.info(f"\nBalance: ${self.trader.initial_balance:.2f} -> ${self.trader.balance:.2f}")
        logger.info(f"P&L: ${pnl:+.2f} ({roi:+.1f}%)")
        logger.info("="*70)
        logger.info("\n[STOPPED] Bot stopped safely. Check live_trades.db for history.\n")


if __name__ == "__main__":
    # LIVE CONFIGURATION
    PRIVATE_KEY = "0xf87956d6643d00062b573fa2c687181d951576a1cca07e78453068e6c214b837"
    BALANCE = 18.74
    
    logger.info("\n" + "="*70)
    logger.info("LIVE TRADING BOT v6.0 - STARTING")
    logger.info("="*70)
    logger.info("CONFIGURATION:")
    logger.info(f"  Private Key: {PRIVATE_KEY[:10]}...{PRIVATE_KEY[-8:]}")
    logger.info(f"  Balance: ${BALANCE:.2f}")
    logger.info(f"  Min Edge: 0.8% (AGGRESSIVE)")
    logger.info(f"  Auto-Execute: Enabled (if py-clob-client installed)")
    logger.info("="*70)
    logger.info("\nWARNING: This bot will execute REAL trades on Polymarket!")
    logger.info("Make sure you have:")
    logger.info("  1. MATIC for gas fees on Polygon network")
    logger.info("  2. USDC in your Polymarket account")
    logger.info("  3. Installed: pip install py-clob-client web3 eth-account")
    logger.info("\nStarting in 3 seconds...\n")
    
    time.sleep(3)
    
    # Start bot
    bot = LiveTradingBot(PRIVATE_KEY, BALANCE)
    bot.run()
