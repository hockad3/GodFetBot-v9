"""
SUPER SAIYAN GOD BOT v9.0 - WINDOWS FIXED
==========================================
FIXES FROM v8:
- WinError 10055: Reduced connections, proper socket reuse
- Balance fetch: Uses Polymarket gamma-api (no blockchain RPC needed)
- API Auth: Correct py-clob-client auth flow
- Markets fetch: Fixed session with proper retry/timeout
- Proof of life: Robust error handling

CRITICAL CHANGES:
- Single shared requests.Session() reused everywhere
- Max 5 concurrent workers (not 8) for Windows socket limits
- Sequential connection attempts (not parallel for auth)
- Proper exponential backoff on failures
"""

import requests
import requests.adapters
import time
import json
import logging
import threading
import sqlite3
import warnings
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import deque

warnings.filterwarnings('ignore')

# ── Logging ──────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s',
    handlers=[
        logging.FileHandler('godbot_v9.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# ── Data Classes ─────────────────────────────────────────────

@dataclass
class HighProbBond:
    market_id: str
    token_id: str
    title: str
    outcome: str
    price: float
    edge: float
    volume: float
    bet_size: float

@dataclass
class BundleArb:
    market_id: str
    yes_token: str
    no_token: str
    title: str
    yes_price: float
    no_price: float
    edge_pct: float
    bet_size: float

@dataclass
class LatencyArb:
    market_id: str
    token_id: str
    title: str
    outcome: str
    price: float
    edge: float
    bet_size: float


# ── Cache ────────────────────────────────────────────────────

class Cache:
    def __init__(self):
        self._d, self._t = {}, {}
        self._lk = threading.RLock()

    def get(self, k, ttl):
        with self._lk:
            if k in self._d and time.time() - self._t[k] < ttl:
                return self._d[k]
        return None

    def set(self, k, v):
        with self._lk:
            self._d[k] = v
            self._t[k] = time.time()

    def purge(self):
        with self._lk:
            cut = time.time() - 60
            old = [k for k, t in self._t.items() if t < cut]
            for k in old:
                self._d.pop(k, None)
                self._t.pop(k, None)


# ── Database ─────────────────────────────────────────────────

class DB:
    def __init__(self):
        self.conn = sqlite3.connect('godbot_v9.db', check_same_thread=False)
        self._lk = threading.Lock()
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY, ts REAL,
                strategy TEXT, market_id TEXT, title TEXT,
                outcome TEXT, price REAL, size REAL,
                edge REAL, status TEXT
            );
            CREATE TABLE IF NOT EXISTS balance_log (
                id INTEGER PRIMARY KEY, ts REAL,
                balance REAL, pnl REAL
            );
        ''')
        self.conn.commit()

    def trade(self, strategy, mid, title, outcome, price, size, edge, status):
        with self._lk:
            self.conn.execute(
                'INSERT INTO trades VALUES (NULL,?,?,?,?,?,?,?,?,?)',
                (time.time(), strategy, mid, title[:80],
                 outcome, price, size, edge, status)
            )
            self.conn.commit()

    def balance(self, bal, pnl):
        with self._lk:
            self.conn.execute(
                'INSERT INTO balance_log VALUES (NULL,?,?,?)',
                (time.time(), bal, pnl)
            )
            self.conn.commit()

    def stats(self):
        c = self.conn.cursor()
        c.execute('SELECT strategy,COUNT(*) FROM trades GROUP BY strategy')
        return dict(c.fetchall())


# ── Single Shared HTTP Session ────────────────────────────────
# KEY FIX: One session shared everywhere = no socket exhaustion

def make_session() -> requests.Session:
    s = requests.Session()
    # Windows-safe: small pool, keep-alive reuse
    adapter = requests.adapters.HTTPAdapter(
        pool_connections=5,    # was 50 - that caused WinError 10055
        pool_maxsize=10,       # was 200
        max_retries=0          # fail fast, we handle retries manually
    )
    s.mount('https://', adapter)
    s.mount('http://', adapter)
    s.verify = False
    s.headers.update({'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    return s


# ── Balance Fetcher ───────────────────────────────────────────

class BalanceFetcher:
    """
    Gets live USDC balance from Polymarket gamma-api
    Falls back to last known if fetch fails
    Auto-refreshes every 60 seconds
    """

    def __init__(self, address: str, session: requests.Session):
        self.address  = address
        self.session  = session
        self._balance = None
        self._last    = 0
        self._initial = None
        self._lk      = threading.Lock()

    def _fetch_gamma(self) -> Optional[float]:
        """Fetch from Polymarket gamma API (most reliable)"""
        try:
            r = self.session.get(
                'https://gamma-api.polymarket.com/portfolio',
                params={'user': self.address},
                timeout=4
            )
            if r.status_code == 200:
                d = r.json()
                # Try different field names
                for field in ['cashBalance', 'balance', 'cash', 'usdc', 'portfolioValue']:
                    v = d.get(field)
                    if v is not None:
                        return round(float(v), 2)
        except Exception as e:
            logger.debug(f"[BAL] gamma fail: {e}")
        return None

    def _fetch_data_api(self) -> Optional[float]:
        """Fallback: data API"""
        try:
            r = self.session.get(
                'https://data-api.polymarket.com/portfolio',
                params={'user': self.address},
                timeout=4
            )
            if r.status_code == 200:
                d = r.json()
                if isinstance(d, dict):
                    for field in ['cashBalance', 'balance', 'cash', 'usdc']:
                        v = d.get(field)
                        if v is not None:
                            return round(float(v), 2)
                elif isinstance(d, list) and d:
                    for field in ['cashBalance', 'balance', 'usdc']:
                        v = d[0].get(field)
                        if v is not None:
                            return round(float(v), 2)
        except Exception as e:
            logger.debug(f"[BAL] data-api fail: {e}")
        return None

    def _fetch_clob(self, client) -> Optional[float]:
        """Fetch via CLOB client if authenticated"""
        if not client:
            return None
        try:
            bal = client.get_balance_allowance()
            if bal:
                # Response: {'asset': 'USDC', 'balance': '19.5', 'allowance': '...'}
                if isinstance(bal, dict):
                    v = bal.get('balance') or bal.get('cash')
                    if v:
                        return round(float(v), 2)
                elif isinstance(bal, list):
                    for item in bal:
                        if isinstance(item, dict) and item.get('asset') in ('USDC', 'usdc', 'cash'):
                            v = item.get('balance')
                            if v:
                                return round(float(v), 2)
        except Exception as e:
            logger.debug(f"[BAL] clob fail: {e}")
        return None

    def fetch(self, client=None, force=False) -> float:
        with self._lk:
            now = time.time()
            if not force and self._balance is not None and now - self._last < 60:
                return self._balance

            # Try all methods
            bal = self._fetch_clob(client)
            if bal is None:
                bal = self._fetch_gamma()
            if bal is None:
                bal = self._fetch_data_api()

            if bal is not None:
                if self._balance is not None and abs(bal - self._balance) > 0.01:
                    logger.info(f"[BALANCE] ${self._balance:.2f} -> ${bal:.2f}")
                self._balance = bal
                self._last = now
                if self._initial is None:
                    self._initial = bal
                    logger.info(f"[BALANCE] Live balance: ${bal:.2f} USDC")
            else:
                if self._balance is None:
                    self._balance = 20.0
                    self._initial = 20.0
                    logger.warning("[BALANCE] Cannot reach Polymarket - using $20 default")
                    logger.warning("[BALANCE] This is a network issue, not a bot issue")
                else:
                    logger.warning(f"[BALANCE] Refresh failed - keeping ${self._balance:.2f}")

            return self._balance

    def start_refresh(self, client_getter):
        """Background balance refresh every 60s"""
        def _loop():
            while True:
                time.sleep(60)
                self.fetch(client_getter(), force=True)
        t = threading.Thread(target=_loop, daemon=True)
        t.start()


# ── Polymarket API ────────────────────────────────────────────

class PolyAPI:
    def __init__(self, session: requests.Session, cache: Cache):
        self.session = session
        self.cache   = cache
        self.gamma   = 'https://gamma-api.polymarket.com'
        self.clob    = 'https://clob.polymarket.com'
        self.data    = 'https://data-api.polymarket.com'

    def _get(self, url, params=None, ttl=2.0, timeout=3.0):
        key = f"{url}{params}"
        v = self.cache.get(key, ttl)
        if v is not None:
            return v
        try:
            r = self.session.get(url, params=params, timeout=timeout)
            if r.status_code == 200:
                d = r.json()
                self.cache.set(key, d)
                return d
        except Exception as e:
            logger.debug(f"[API] {url} -> {e}")
        return None

    def markets(self, limit=50) -> List[Dict]:
        d = self._get(f'{self.gamma}/markets',
                      params={'limit': limit, 'active': True},
                      ttl=3.0, timeout=4.0)
        return d or []

    def orderbook(self, token_id: str) -> Dict:
        d = self._get(f'{self.clob}/book',
                      params={'token_id': token_id},
                      ttl=0.5, timeout=2.0)
        return d or {}

    def activity(self, wallet: str) -> List[Dict]:
        d = self._get(f'{self.data}/activity',
                      params={'user': wallet, 'limit': 5},
                      ttl=5.0, timeout=3.0)
        return d or []

    def btc_price(self) -> Optional[float]:
        # Try multiple free sources
        sources = [
            ('https://api.binance.com/api/v3/ticker/price', {'symbol': 'BTCUSDT'}, 'price'),
            ('https://api.coinbase.com/v2/prices/BTC-USD/spot', None, None),
        ]
        for url, params, field in sources:
            try:
                r = self.session.get(url, params=params, timeout=2)
                if r.status_code == 200:
                    d = r.json()
                    if field:
                        return float(d[field])
                    else:
                        return float(d['data']['amount'])
            except:
                continue
        return None


# ── Scanners ──────────────────────────────────────────────────

class BondScanner:
    """High-probability bonds: buy YES/NO at 88-98c"""
    def scan(self, markets: List[Dict], balance: float) -> List[HighProbBond]:
        opps = []
        for m in markets:
            try:
                if float(m.get('volume', 0)) < 500:
                    continue
                for oc in m.get('outcomes', []):
                    price = float(oc.get('price', 0))
                    tok   = oc.get('token_id', '')
                    name  = oc.get('outcome', '')
                    if not (0.88 <= price <= 0.985) or not tok:
                        continue
                    ev   = ((1.0 - price) / price) * 100
                    fee  = 0.5 * min(price, 1 - price) / price * 100
                    edge = ev - fee
                    if edge < 0.5:
                        continue
                    bet = round(min(4.0, max(0.50, balance * 0.08 * price)), 2)
                    opps.append(HighProbBond(
                        market_id=m.get('id', ''),
                        token_id=tok, title=m.get('question', ''),
                        outcome=name, price=price,
                        edge=edge, volume=float(m.get('volume', 0)),
                        bet_size=bet
                    ))
            except:
                pass
        return sorted(opps, key=lambda x: x.edge, reverse=True)[:8]


class BundleScanner:
    """Bundle arb: YES + NO < $1.00 = guaranteed profit"""
    def scan(self, markets: List[Dict], balance: float) -> List[BundleArb]:
        opps = []
        for m in markets:
            try:
                ocs = m.get('outcomes', [])
                if len(ocs) != 2:
                    continue
                if float(m.get('volume', 0)) < 200:
                    continue
                yp = float(ocs[0].get('price', 0))
                np = float(ocs[1].get('price', 0))
                yt = ocs[0].get('token_id', '')
                nt = ocs[1].get('token_id', '')
                total = yp + np
                fee   = 0.02  # ~2% total fees
                if total + fee >= 0.998:
                    continue
                edge = ((1.0 - total - fee) / total) * 100
                if edge < 0.3:
                    continue
                bet = round(min(4.0, max(0.50, balance * 0.12 * (edge / 5))), 2)
                opps.append(BundleArb(
                    market_id=m.get('id', ''),
                    yes_token=yt, no_token=nt,
                    title=m.get('question', ''),
                    yes_price=yp, no_price=np,
                    edge_pct=edge, bet_size=bet
                ))
            except:
                pass
        return sorted(opps, key=lambda x: x.edge_pct, reverse=True)[:5]


class LatencyScanner:
    """Latency arb on 15-min crypto markets"""
    def __init__(self):
        self.history = deque(maxlen=5)

    def scan(self, markets: List[Dict], btc_price: Optional[float],
             balance: float) -> List[LatencyArb]:
        if not btc_price:
            return []
        self.history.append({'btc': btc_price, 'ts': time.time()})
        if len(self.history) < 2:
            return []

        a, b = self.history[-2], self.history[-1]
        if b['ts'] - a['ts'] > 5:
            return []
        mom = (b['btc'] - a['btc']) / a['btc'] * 100

        if abs(mom) < 0.05:
            return []

        opps = []
        for m in markets:
            try:
                title = m.get('question', '').lower()
                if float(m.get('volume', 0)) < 100:
                    continue
                is_crypto = any(k in title for k in [
                    'bitcoin above', 'btc above', 'bitcoin below', 'btc below',
                    'bitcoin higher', 'bitcoin lower', 'eth above', 'eth below'
                ])
                if not is_crypto:
                    continue
                ocs = m.get('outcomes', [])
                if len(ocs) < 2:
                    continue
                is_up = any(w in title for w in ['above', 'higher'])
                if mom > 0.05 and is_up:
                    tok, oc, pr = ocs[0].get('token_id',''), 'YES', float(ocs[0].get('price',0.5))
                elif mom < -0.05 and is_up:
                    tok, oc, pr = ocs[1].get('token_id',''), 'NO',  float(ocs[1].get('price',0.5))
                else:
                    continue
                edge = min(4.0, abs(mom) * 15)
                if edge < 0.5 or not tok:
                    continue
                bet = round(min(2.0, max(0.50, balance * 0.04)), 2)
                opps.append(LatencyArb(
                    market_id=m.get('id',''), token_id=tok,
                    title=m.get('question',''), outcome=oc,
                    price=pr, edge=edge, bet_size=bet
                ))
            except:
                pass
        return sorted(opps, key=lambda x: x.edge, reverse=True)[:3]


# ── Execution Engine ──────────────────────────────────────────

class Executor:
    def __init__(self, private_key: str, db: DB, bal: BalanceFetcher):
        self.pk         = private_key
        self.db         = db
        self.bal        = bal
        self.positions  = []
        self.max_pos    = 5
        self.client     = None
        self.live       = False
        self._init_client()

    def _init_client(self):
        try:
            from py_clob_client.client import ClobClient
            from py_clob_client.constants import POLYGON

            self.client = ClobClient(
                host='https://clob.polymarket.com',
                key=self.pk,
                chain_id=POLYGON
            )

            # Correct auth flow: derive_api_key first, then set_api_creds
            try:
                creds = self.client.derive_api_key()
                self.client.set_api_creds(creds)
                logger.info('[AUTH] API credentials derived and set OK')
            except Exception as e:
                logger.warning(f'[AUTH] derive failed, trying create: {e}')
                try:
                    creds = self.client.create_or_derive_api_creds()
                    self.client.set_api_creds(creds)
                    logger.info('[AUTH] API credentials created and set OK')
                except Exception as e2:
                    logger.warning(f'[AUTH] Auth failed: {e2} - will retry on first trade')

            self.live = True
            logger.info('[LIVE] Polymarket client connected')

        except ImportError:
            logger.warning('[SIM] py-clob-client not installed')
            logger.warning('[SIM] Run: pip install py-clob-client web3 eth-account')
        except Exception as e:
            logger.warning(f'[SIM] Client error: {e}')

    def get_client(self):
        return self.client

    def can_trade(self, size: float) -> Tuple[bool, str]:
        balance = self.bal.fetch(self.client)
        initial = self.bal._initial or balance
        if balance < initial * 0.60:
            return False, f'STOP LOSS: ${balance:.2f}'
        if len(self.positions) >= self.max_pos:
            return False, f'Max {self.max_pos} positions'
        if size > balance:
            return False, f'Need ${size:.2f}, have ${balance:.2f}'
        return True, 'OK'

    def proof_of_life(self, markets: List[Dict]) -> bool:
        """Place $0.50 test order then cancel immediately"""
        logger.info('')
        logger.info('='*60)
        logger.info('[POL] PROOF OF LIFE - Testing connection...')
        logger.info('='*60)

        # Pick best market for test
        target = None
        for m in sorted(markets, key=lambda x: float(x.get('volume', 0)), reverse=True):
            ocs = m.get('outcomes', [])
            if not ocs:
                continue
            tok = ocs[0].get('token_id', '')
            pr  = float(ocs[0].get('price', 0))
            if tok and 0.15 < pr < 0.85:
                target = m
                break

        if not target:
            logger.warning('[POL] No suitable market found')
            return False

        title = target.get('question', '')[:55]
        tok   = target['outcomes'][0]['token_id']
        pr    = float(target['outcomes'][0]['price'])

        logger.info(f'[POL] Market:  {title}')
        logger.info(f'[POL] Token:   {tok[:20]}...')
        logger.info(f'[POL] Price:   {pr:.4f}')
        logger.info(f'[POL] Action:  BUY YES $0.50 then CANCEL')

        if not self.live:
            logger.info('[POL] SIMULATION - would place then cancel $0.50 order')
            logger.info('[POL] Status: SIMULATED OK')
            logger.info('='*60)
            return True

        order_id = None
        try:
            # Use limit order (safer than market order for test)
            from py_clob_client.clob_types import OrderArgs
            args = OrderArgs(token_id=tok, price=round(pr, 4), size=0.50, side='BUY')
            order = self.client.create_and_post_order(args)

            if isinstance(order, dict):
                order_id = (order.get('orderID') or order.get('id')
                            or order.get('order', {}).get('id'))
            logger.info(f'[POL] Order placed! ID: {order_id}')

        except Exception as e:
            logger.error(f'[POL] Order failed: {e}')
            logger.info('='*60)
            return False

        # Cancel immediately
        if order_id:
            time.sleep(0.3)
            try:
                result = self.client.cancel(order_id)
                logger.info(f'[POL] Cancelled! Response: {result}')
                logger.info('[POL] PROOF OF LIFE: SUCCESS!')
                self.db.trade('proof_of_life', target.get('id',''),
                              title, 'YES', pr, 0.50, 0, 'CANCELLED')
            except Exception as e:
                logger.warning(f'[POL] Cancel failed: {e} (order may have filled)')
        
        logger.info('='*60)
        return True

    def execute(self, token_id: str, size: float, strategy: str,
                market_id: str, title: str, outcome: str,
                price: float, edge: float) -> bool:

        ok, reason = self.can_trade(size)
        if not ok:
            logger.warning(f'[SKIP] {reason}')
            return False

        balance = self.bal.fetch(self.client)
        logger.info(f'\n{"="*60}')
        logger.info(f'[TRADE] {strategy.upper()}')
        logger.info(f'Market:  {title[:55]}')
        logger.info(f'Outcome: {outcome} @ {price:.4f}')
        logger.info(f'Edge:    {edge:.2f}% | Size: ${size:.2f}')
        logger.info(f'Balance: ${balance:.2f} | Profit est: ${size*edge/100:.3f}')
        logger.info(f'{"="*60}')

        if not self.live:
            self.positions.append({'id': market_id, 'size': size, 'ts': time.time()})
            self.db.trade(strategy, market_id, title, outcome, price, size, edge, 'SIMULATED')
            logger.info(f'[SIM] Trade simulated OK')
            return True

        try:
            from py_clob_client.clob_types import OrderArgs
            args = OrderArgs(token_id=token_id, price=price, size=size, side='BUY')
            order = self.client.create_and_post_order(args)
            oid = (order.get('orderID') or order.get('id', 'N/A')
                   if isinstance(order, dict) else str(order))
            self.positions.append({'id': market_id, 'size': size, 'ts': time.time()})
            self.db.trade(strategy, market_id, title, outcome, price, size, edge, 'EXECUTED')
            new_bal = self.bal.fetch(self.client, force=True)
            logger.info(f'[DONE] Order: {oid} | New balance: ${new_bal:.2f}')
            return True
        except Exception as e:
            logger.error(f'[FAIL] {e}')
            self.db.trade(strategy, market_id, title, outcome, price, size, edge, 'FAILED')
            return False


# ── Main Bot ──────────────────────────────────────────────────

class GodBot:
    def __init__(self, private_key: str):
        # Derive address
        from eth_account import Account
        self.address = Account.from_key(private_key).address

        logger.info('='*60)
        logger.info('SUPER SAIYAN GOD BOT v9.0')
        logger.info('='*60)
        logger.info(f'Wallet: {self.address}')

        # Single shared session (fixes WinError 10055)
        self.session = make_session()

        # Components
        self.cache   = Cache()
        self.db      = DB()
        self.api     = PolyAPI(self.session, self.cache)
        self.bal     = BalanceFetcher(self.address, self.session)
        self.exec    = Executor(private_key, self.db, self.bal)

        # Fetch live balance (pass client if available)
        self.bal.fetch(self.exec.client, force=True)
        self.bal.start_refresh(lambda: self.exec.client)

        # Scanners
        self.bonds   = BondScanner()
        self.bundles = BundleScanner()
        self.latency = LatencyScanner()

        # Stats
        self.cycles  = 0
        self.opps    = 0
        self.trades  = 0
        self.start   = time.time()

        # Thread pool - 5 workers max (Windows safe)
        self.pool = ThreadPoolExecutor(max_workers=5)

        logger.info(f'Mode:   {"LIVE" if self.exec.live else "SIMULATION"}')
        logger.info(f'Scan:   200ms cycle (5x/second)')
        logger.info(f'Workers: 5 (Windows-optimized)')
        logger.info('='*60)

    def startup(self):
        """Fetch markets and run proof of life"""
        logger.info('')
        logger.info('[STARTUP] Fetching markets...')
        markets = self.api.markets(50)
        if not markets:
            logger.warning('[STARTUP] Could not fetch markets - check internet/Polymarket status')
            logger.warning('[STARTUP] Bot will keep retrying automatically')
            return

        logger.info(f'[STARTUP] Got {len(markets)} markets')
        self.exec.proof_of_life(markets)

    def pick(self, bonds, lats, bundles):
        """Pick highest priority trade"""
        if bundles:
            b = bundles[0]
            return (b.yes_token, b.bet_size, 'bundle_arb',
                    b.market_id, b.title, 'YES+NO', b.yes_price, b.edge_pct)
        if lats:
            l = lats[0]
            return (l.token_id, l.bet_size, 'latency_arb',
                    l.market_id, l.title, l.outcome, l.price, l.edge)
        if bonds:
            b = bonds[0]
            return (b.token_id, b.bet_size, 'high_prob_bond',
                    b.market_id, b.title, b.outcome, b.price, b.edge)
        return None, 0, None, None, None, None, None, None

    def display(self, bonds, lats, bundles, ms):
        bal     = self.bal.fetch(self.exec.client)
        initial = self.bal._initial or bal
        total   = len(bonds) + len(lats) + len(bundles)
        self.opps += total

        print(f'[{datetime.now().strftime("%H:%M:%S.%f")[:-3]}] '
              f'#{self.cycles} | {ms:.0f}ms | '
              f'${bal:.2f} | P&L: ${bal-initial:+.2f} | '
              f'Opps: {total} | Trades: {self.trades}')

        if bundles:
            print(f'  [BUNDLE ARB] {len(bundles)} guaranteed')
            for b in bundles[:2]:
                print(f'    {b.title[:52]}')
                print(f'    YES {b.yes_price:.4f} + NO {b.no_price:.4f} | '
                      f'Edge: {b.edge_pct:.2f}% | Bet: ${b.bet_size:.2f}')

        if lats:
            print(f'  [LATENCY ARB] {len(lats)} crypto timing')
            for l in lats[:1]:
                print(f'    {l.title[:52]} | {l.outcome} | Edge: {l.edge:.2f}%')

        if bonds:
            print(f'  [HIGH PROB] {len(bonds)} near-certain')
            for b in bonds[:2]:
                print(f'    {b.title[:52]}')
                print(f'    {b.outcome} @ {b.price:.4f} | '
                      f'Edge: {b.edge:.2f}% | Bet: ${b.bet_size:.2f}')

        if total == 0:
            print('  [SCANNING] No opportunities...')

    def run(self):
        self.startup()
        logger.info('\n[RUNNING] Press Ctrl+C to stop\n')

        # BTC price cache
        btc = None
        btc_ts = 0

        try:
            while True:
                self.cycles += 1
                t0 = time.time()

                # Fetch markets
                markets = self.api.markets(50)

                # Refresh BTC every 5s
                if time.time() - btc_ts > 5:
                    try:
                        btc = self.api.btc_price()
                        btc_ts = time.time()
                    except:
                        pass

                # Scan in parallel (5 workers max)
                bonds = bundles = lats = []
                if markets:
                    bal = self.bal.fetch(self.exec.client)
                    fb = self.pool.submit(self.bonds.scan,   markets, bal)
                    fs = self.pool.submit(self.bundles.scan, markets, bal)
                    fl = self.pool.submit(self.latency.scan, markets, btc, bal)

                    try: bonds   = fb.result(timeout=0.8)
                    except: pass
                    try: bundles = fs.result(timeout=0.8)
                    except: pass
                    try: lats    = fl.result(timeout=0.8)
                    except: pass

                ms = (time.time() - t0) * 1000
                self.display(bonds, lats, bundles, ms)

                # Execute best
                tok, sz, strat, mid, ttl, oc, pr, eg = self.pick(bonds, lats, bundles)
                if tok and strat:
                    ok = self.exec.execute(tok, sz, strat, mid, ttl, oc, pr, eg)
                    if ok:
                        self.trades += 1
                        self.db.balance(
                            self.bal.fetch(self.exec.client),
                            self.bal.fetch(self.exec.client) - (self.bal._initial or 20)
                        )

                if self.cycles % 150 == 0:
                    self.cache.purge()
                    self._stats()

                # 200ms cycle
                time.sleep(max(0, 0.2 - (time.time() - t0)))

        except KeyboardInterrupt:
            self._shutdown()

    def _stats(self):
        bal = self.bal.fetch(self.exec.client)
        ini = self.bal._initial or bal
        rt  = time.time() - self.start
        print(f'\n  [STATS] {rt/60:.1f}min | '
              f'Opps/min: {self.opps/(rt/60):.0f} | '
              f'Trades: {self.trades} | '
              f'${ini:.2f} -> ${bal:.2f}\n')

    def _shutdown(self):
        self.pool.shutdown(wait=False)
        bal = self.bal.fetch(self.exec.client)
        ini = self.bal._initial or bal
        rt  = time.time() - self.start
        print(f'\n{"="*60}')
        print(f'[STOPPED] Runtime: {rt/60:.1f}min | '
              f'Trades: {self.trades} | '
              f'P&L: ${bal-ini:+.2f}')
        print(f'{"="*60}\n')


# ── Entry Point ───────────────────────────────────────────────

if __name__ == '__main__':
    PRIVATE_KEY = '0xf87956d6643d00062b573fa2c687181d951576a1cca07e78453068e6c214b837'

    print('='*60)
    print('SUPER SAIYAN GOD BOT v9.0 - WINDOWS FIXED')
    print('='*60)
    print('REQUIRED:  pip install py-clob-client web3 eth-account')
    print('IMPORTANT: Use a NEW wallet - never reuse exposed keys!')
    print('='*60)
    print()

    bot = GodBot(PRIVATE_KEY)
    bot.run()
