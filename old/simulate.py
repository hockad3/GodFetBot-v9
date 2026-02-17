"""
Backtesting and Simulation Script
Test your strategy with historical data or simulated markets
"""

import random
import logging
from datetime import datetime, timedelta
from typing import List, Dict
import json

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MarketSimulator:
    """Simulate Polymarket markets for testing"""
    
    def __init__(self):
        self.markets = []
        self.true_outcomes = {}  # Store what actually happens
    
    def generate_test_markets(self, num_markets: int = 50) -> List[Dict]:
        """Generate simulated markets for testing"""
        
        sports_teams = [
            ('Lakers', 'Celtics'), ('Yankees', 'Red Sox'),
            ('Cowboys', 'Eagles'), ('Warriors', 'Nets')
        ]
        
        markets = []
        
        for i in range(num_markets):
            # Randomly select market type
            market_type = random.choice(['sports', 'politics', 'general'])
            
            if market_type == 'sports':
                team1, team2 = random.choice(sports_teams)
                title = f"Will {team1} beat {team2}?"
                
                # Generate "true" probability
                true_prob = random.uniform(0.3, 0.7)
                
                # Market price with some noise/inefficiency
                noise = random.uniform(-0.1, 0.1)
                market_prob = max(0.1, min(0.9, true_prob + noise))
                
            else:
                title = f"Simulated event {i}"
                true_prob = random.uniform(0.2, 0.8)
                market_prob = true_prob + random.uniform(-0.05, 0.05)
            
            market = {
                'id': f'market_{i}',
                'question': title,
                'outcomes': [
                    {'price': market_prob}
                ],
                'type': market_type,
                'true_probability': true_prob  # This wouldn't exist in real data
            }
            
            markets.append(market)
            
            # Store true outcome
            self.true_outcomes[f'market_{i}'] = random.random() < true_prob
        
        return markets
    
    def resolve_market(self, market_id: str) -> bool:
        """Return whether YES won"""
        return self.true_outcomes.get(market_id, False)


class BacktestEngine:
    """Backtest a betting strategy with Kelly Criterion and position limits"""
    
    def __init__(
        self, 
        initial_balance: float = 100,
        stop_loss_percent: float = 0.5,
        max_bet_pct: float = 0.05,  # Max 5% per bet
        min_bet_size: float = 2.0,
        max_concurrent_positions: int = 5,
        kelly_fraction: float = 0.10  # 10% Kelly - very conservative
    ):
        self.initial_balance = initial_balance
        self.balance = initial_balance
        self.stop_loss_percent = stop_loss_percent
        self.max_bet_pct = max_bet_pct
        self.min_bet_size = min_bet_size
        self.max_concurrent_positions = max_concurrent_positions
        self.kelly_fraction = kelly_fraction
        
        self.trades = []
        self.open_positions = []  # Track concurrent positions
        self.results = {
            'total_bets': 0,
            'wins': 0,
            'losses': 0,
            'total_profit': 0,
            'max_drawdown': 0,
            'peak_balance': initial_balance,
            'skipped_no_slots': 0,
            'skipped_too_small': 0
        }
    
    def calculate_kelly_bet_size(self, edge: float, win_prob: float) -> float:
        """Calculate bet size using Kelly Criterion"""
        if edge <= 0 or win_prob <= 0:
            return 0
        
        # Kelly formula
        q = 1 - win_prob
        b = (1 / (1 - win_prob)) - 1
        kelly_pct = (win_prob * b - q) / b
        
        # Apply conservative fraction
        kelly_pct = kelly_pct * self.kelly_fraction
        
        # Clamp to max bet percentage
        kelly_pct = max(0, min(kelly_pct, self.max_bet_pct))
        
        # Calculate dollar amount
        bet_size = self.balance * kelly_pct
        
        # Enforce minimum
        if bet_size > 0 and bet_size < self.min_bet_size:
            bet_size = self.min_bet_size if self.balance >= self.min_bet_size else 0
        
        # Never exceed max bet pct
        max_allowed = self.balance * self.max_bet_pct
        bet_size = min(bet_size, max_allowed)
        
        return bet_size
    
    def place_bet(
        self,
        market_id: str,
        market_prob: float,
        estimated_true_prob: float,
        edge: float,
        win_prob: float = 0.6  # Estimated win probability
    ) -> bool:
        """Record a bet with Kelly Criterion sizing and position limits"""
        
        # Check stop loss
        loss_pct = ((self.initial_balance - self.balance) / self.initial_balance) * 100
        if loss_pct >= self.stop_loss_percent:
            logger.warning(f"Stop loss triggered at {loss_pct:.2f}%")
            return False
        
        # Check position limits
        if len(self.open_positions) >= self.max_concurrent_positions:
            self.results['skipped_no_slots'] += 1
            return False
        
        # Calculate Kelly bet size
        bet_size = self.calculate_kelly_bet_size(edge, win_prob)
        
        # Check minimum bet size
        if bet_size < self.min_bet_size:
            self.results['skipped_too_small'] += 1
            return False
        
        trade = {
            'market_id': market_id,
            'market_prob': market_prob,
            'estimated_prob': estimated_true_prob,
            'bet_size': bet_size,
            'edge': edge,
            'timestamp': datetime.now().isoformat()
        }
        
        self.trades.append(trade)
        self.open_positions.append(market_id)
        
        return True
    
    def resolve_trades(self, simulator: MarketSimulator):
        """Resolve all trades based on actual outcomes"""
        
        for trade in self.trades:
            market_id = trade['market_id']
            bet_size = trade['bet_size']
            market_prob = trade['market_prob']
            
            # Get actual outcome
            outcome = simulator.resolve_market(market_id)
            
            # Calculate P&L
            if outcome:  # YES won
                # Win amount = bet_size / price (minus 2% fees)
                payout = (bet_size / market_prob) * 0.98
                profit = payout - bet_size
                self.balance += profit
                self.results['wins'] += 1
            else:  # NO won
                profit = -bet_size
                self.balance += profit
                self.results['losses'] += 1
            
            self.results['total_bets'] += 1
            self.results['total_profit'] += profit
            
            # Track drawdown
            if self.balance > self.results['peak_balance']:
                self.results['peak_balance'] = self.balance
            
            drawdown = self.results['peak_balance'] - self.balance
            if drawdown > self.results['max_drawdown']:
                self.results['max_drawdown'] = drawdown
            
            trade['outcome'] = outcome
            trade['profit'] = profit
            
            # Remove from open positions
            if market_id in self.open_positions:
                self.open_positions.remove(market_id)
    
    def print_results(self):
        """Print backtest results with enhanced metrics"""
        
        win_rate = (self.results['wins'] / self.results['total_bets'] * 100 
                   if self.results['total_bets'] > 0 else 0)
        
        roi = ((self.balance - self.initial_balance) / self.initial_balance * 100)
        
        print("\n" + "=" * 60)
        print("💰 BACKTEST RESULTS ($100 BUDGET SIMULATION)")
        print("=" * 60)
        print(f"Initial Balance: ${self.initial_balance:,.2f}")
        print(f"Final Balance: ${self.balance:,.2f}")
        print(f"Total P&L: ${self.results['total_profit']:,.2f}")
        print(f"ROI: {roi:+.2f}%")
        print(f"")
        print(f"📊 TRADE STATISTICS:")
        print(f"Total Bets Placed: {self.results['total_bets']}")
        print(f"Wins: {self.results['wins']} ({win_rate:.1f}%)")
        print(f"Losses: {self.results['losses']}")
        print(f"")
        print(f"🛡️  RISK MANAGEMENT:")
        print(f"Max Drawdown: ${self.results['max_drawdown']:,.2f} ({self.results['max_drawdown']/self.initial_balance*100:.1f}%)")
        print(f"Peak Balance: ${self.results['peak_balance']:,.2f}")
        print(f"Max Bet Size: ${self.initial_balance * self.max_bet_pct:.2f} ({self.max_bet_pct*100:.0f}% of initial)")
        print(f"Max Concurrent Positions: {self.max_concurrent_positions}")
        print(f"")
        print(f"⚠️  OPPORTUNITIES SKIPPED:")
        print(f"Skipped (no position slots): {self.results['skipped_no_slots']}")
        print(f"Skipped (bet too small): {self.results['skipped_too_small']}")
        print("=" * 60)
        
        # Calculate Sharpe-like metric
        if self.trades:
            profits = [t.get('profit', 0) for t in self.trades]
            avg_profit = sum(profits) / len(profits)
            std_profit = (sum((p - avg_profit) ** 2 for p in profits) / len(profits)) ** 0.5
            
            if std_profit > 0:
                sharpe = avg_profit / std_profit
                print(f"📈 Risk-Adjusted Return (Sharpe-like): {sharpe:.2f}")
            
            # Average bet size
            avg_bet = sum(t.get('bet_size', 0) for t in self.trades) / len(self.trades)
            print(f"💵 Average Bet Size: ${avg_bet:.2f} ({avg_bet/self.initial_balance*100:.1f}% of initial balance)")
            
            print("=" * 60)


def run_simulation():
    """Run a complete simulation with $100 budget and Kelly Criterion"""
    
    logger.info("Starting simulation with $100 budget...")
    
    # Create simulator
    simulator = MarketSimulator()
    
    # Generate test markets
    markets = simulator.generate_test_markets(num_markets=100)
    logger.info(f"Generated {len(markets)} test markets")
    
    # Initialize backtest engine with $100 budget
    backtest = BacktestEngine(
        initial_balance=100,  # $100 starting budget
        stop_loss_percent=0.5,
        max_bet_pct=0.05,  # Max 5% per bet
        min_bet_size=2.0,  # Min $2 bet
        max_concurrent_positions=5,  # Max 5 positions
        kelly_fraction=0.10  # 10% Kelly - very conservative
    )
    
    # Strategy parameters
    MIN_EDGE = 0.03  # 3% minimum edge
    
    # Analyze markets and place bets
    opportunities = 0
    
    for market in markets:
        market_id = market['id']
        market_prob = market['outcomes'][0]['price']
        true_prob = market['true_probability']  # We have this in simulation
        
        # In real bot, you'd estimate true_prob from external sources
        # Here we add noise to simulate estimation error
        estimated_prob = true_prob + random.uniform(-0.05, 0.05)
        estimated_prob = max(0.1, min(0.9, estimated_prob))
        
        # Calculate edge
        if estimated_prob > market_prob:
            edge = (estimated_prob - market_prob) / market_prob
        else:
            edge = ((1 - estimated_prob) - (1 - market_prob)) / (1 - market_prob)
        
        # Check if edge meets threshold
        if abs(edge) >= MIN_EDGE:
            opportunities += 1
            
            # Place bet with Kelly sizing
            backtest.place_bet(
                market_id=market_id,
                market_prob=market_prob,
                estimated_true_prob=estimated_prob,
                edge=abs(edge),
                win_prob=0.6  # Estimated 60% win rate
            )
    
    logger.info(f"Found {opportunities} betting opportunities")
    
    # Resolve all trades
    backtest.resolve_trades(simulator)
    
    # Print results
    backtest.print_results()
    
    # Save detailed results
    with open('backtest_results.json', 'w') as f:
        json.dump({
            'config': {
                'initial_balance': backtest.initial_balance,
                'min_edge': MIN_EDGE,
                'max_bet_pct': backtest.max_bet_pct,
                'min_bet_size': backtest.min_bet_size,
                'max_concurrent_positions': backtest.max_concurrent_positions,
                'kelly_fraction': backtest.kelly_fraction,
                'stop_loss': backtest.stop_loss_percent
            },
            'results': backtest.results,
            'trades': backtest.trades
        }, f, indent=2)
    
    logger.info("Detailed results saved to backtest_results.json")


if __name__ == "__main__":
    # Run multiple simulations to test variance with $100 budget
    num_simulations = 100
    
    print("\n" + "=" * 60)
    print(f"🎲 Running {num_simulations} simulations with $100 budget...")
    print("=" * 60)
    print(f"Settings:")
    print(f"  • Initial Balance: $100")
    print(f"  • Max Bet: 5% ($5)")
    print(f"  • Max Positions: 5 concurrent")
    print(f"  • Min Edge: 3%")
    print(f"  • Kelly Fraction: 10% (conservative)")
    print("=" * 60 + "\n")
    
    all_rois = []
    all_final_balances = []
    
    for i in range(num_simulations):
        print(f"--- Simulation {i+1}/{num_simulations} ---")
        
        simulator = MarketSimulator()
        markets = simulator.generate_test_markets(100)
        
        # $100 budget with proper risk management
        backtest = BacktestEngine(
            initial_balance=100,
            stop_loss_percent=0.5,
            max_bet_pct=0.05,
            min_bet_size=2.0,
            max_concurrent_positions=5,
            kelly_fraction=0.10
        )
        
        for market in markets:
            market_prob = market['outcomes'][0]['price']
            true_prob = market['true_probability']
            estimated_prob = true_prob + random.uniform(-0.05, 0.05)
            estimated_prob = max(0.1, min(0.9, estimated_prob))
            
            # Calculate edge
            if estimated_prob > market_prob:
                edge = (estimated_prob - market_prob) / market_prob
            else:
                edge = ((1 - estimated_prob) - (1 - market_prob)) / (1 - market_prob)
            
            if abs(edge) >= 0.03:  # 3% minimum edge
                backtest.place_bet(
                    market['id'],
                    market_prob,
                    estimated_prob,
                    abs(edge),
                    0.6  # 60% estimated win rate
                )
        
        backtest.resolve_trades(simulator)
        
        roi = ((backtest.balance - backtest.initial_balance) / 
               backtest.initial_balance * 100)
        all_rois.append(roi)
        all_final_balances.append(backtest.balance)
        
        print(f"Final Balance: ${backtest.balance:.2f}")
        print(f"ROI: {roi:+.2f}%")
        print(f"Trades: {backtest.results['total_bets']} "
              f"(Win Rate: {backtest.results['wins']/max(backtest.results['total_bets'],1)*100:.1f}%)")
        print()
    
    # Summary statistics
    print("\n" + "=" * 60)
    print("📊 SIMULATION SUMMARY ($100 BUDGET)")
    print("=" * 60)
    print(f"Number of runs: {num_simulations}")
    print(f"")
    print(f"💰 BALANCE:")
    print(f"  Average Final: ${sum(all_final_balances)/len(all_final_balances):.2f}")
    print(f"  Best: ${max(all_final_balances):.2f}")
    print(f"  Worst: ${min(all_final_balances):.2f}")
    print(f"")
    print(f"📈 ROI:")
    print(f"  Average: {sum(all_rois)/len(all_rois):+.2f}%")
    print(f"  Best: {max(all_rois):+.2f}%")
    print(f"  Worst: {min(all_rois):+.2f}%")
    print(f"  Std Dev: {(sum((r - sum(all_rois)/len(all_rois))**2 for r in all_rois) / len(all_rois))**0.5:.2f}%")
    print(f"")
    print(f"🎯 CONSISTENCY:")
    profitable = sum(1 for r in all_rois if r > 0)
    print(f"  Profitable runs: {profitable}/{num_simulations} ({profitable/num_simulations*100:.1f}%)")
    print("=" * 60)
    
    # Risk assessment
    print(f"\n🛡️  RISK ASSESSMENT:")
    print(f"  With $100 starting budget:")
    print(f"  • Max possible loss per bet: $5.00 (5%)")
    print(f"  • Max possible loss (5 positions): $25.00 (25%)")
    print(f"  • Actual worst outcome: ${min(all_final_balances):.2f} ({min(all_rois):.1f}%)")
    print(f"  • You kept at least: ${min(all_final_balances):.2f} of your $100")
    print("=" * 60 + "\n")
