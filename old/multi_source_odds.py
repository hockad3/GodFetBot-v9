"""
Real-Time Odds Sources - Multi-Source Implementation
Integrates the fastest updating odds sources across sports, prediction markets, and crypto

Key sources by speed (fastest to slowest):
1. OpticOdds - Sub-second latency, 200+ sportsbooks, WebSocket support
2. OddsJam - 1M+ odds/second processing, 100+ sportsbooks
3. Betfair Exchange - Real-time exchange odds via WebSocket
4. The Odds API - Updates every 10-60 seconds
5. Kalshi - Real-time prediction market API (CFTC regulated)
6. Polymarket - Blockchain-based prediction markets
7. CoinAPI - Millisecond crypto data, 400+ exchanges
"""

import requests
import json
import time
import websocket
import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)


class MultiSourceOddsAggregator:
    """
    Aggregates odds from multiple sources in parallel for fastest possible data
    """
    
    def __init__(self, config: Dict):
        # API Keys
        self.optic_odds_key = config.get('api_keys', {}).get('optic_odds')
        self.oddsjam_key = config.get('api_keys', {}).get('oddsjam')
        self.the_odds_api_key = config.get('api_keys', {}).get('the_odds_api')
        self.betfair_api_key = config.get('api_keys', {}).get('betfair')
        self.kalshi_api_key = config.get('api_keys', {}).get('kalshi')
        self.coinapi_key = config.get('api_keys', {}).get('coinapi')
        self.coingecko_key = config.get('api_keys', {}).get('coingecko')
        
        # Cache settings
        self.cache = {}
        self.cache_duration = 30  # 30 seconds for sports
        self.prediction_cache_duration = 60  # 60 seconds for prediction markets
        
        # Initialize source clients
        self.sports_sources = SportsOddsAggregator(self)
        self.prediction_sources = PredictionMarketAggregator(self)
        self.crypto_sources = CryptoDataAggregator(self)
    
    def get_consensus_odds(self, market_title: str, event_type: str) -> Optional[Dict]:
        """
        Get consensus from multiple sources simultaneously
        
        Returns dict with:
        - consensus_prob: Weighted average probability
        - sources: List of contributing sources with their odds
        - fastest_source: Which source responded first
        - latency: Response time in milliseconds
        """
        start_time = time.time()
        
        if event_type == 'sports':
            result = self.sports_sources.get_multi_source_consensus(market_title)
        elif event_type == 'politics' or event_type == 'general':
            result = self.prediction_sources.get_multi_source_consensus(market_title)
        elif event_type == 'crypto':
            result = self.crypto_sources.get_multi_source_consensus(market_title)
        else:
            return None
        
        if result:
            result['latency_ms'] = (time.time() - start_time) * 1000
        
        return result


class SportsOddsAggregator:
    """
    Aggregates real-time sports odds from multiple sportsbooks
    Priority: Speed > Coverage > Accuracy
    """
    
    def __init__(self, parent):
        self.parent = parent
    
    def get_multi_source_consensus(self, event_description: str) -> Optional[Dict]:
        """
        Query multiple sportsbooks simultaneously and return weighted consensus
        """
        # Parse event description
        sport, teams = self._parse_event_description(event_description)
        
        if not sport or not teams:
            return None
        
        # Query sources in parallel
        with ThreadPoolExecutor(max_workers=5) as executor:
            futures = {
                executor.submit(self._get_opticodds, sport, teams): 'opticodds',
                executor.submit(self._get_oddsjam, sport, teams): 'oddsjam',
                executor.submit(self._get_the_odds_api, sport, teams): 'the_odds_api',
                executor.submit(self._get_betfair, sport, teams): 'betfair',
                executor.submit(self._get_sportsgameodds, sport, teams): 'sportsgameodds'
            }
            
            results = []
            fastest_source = None
            
            for future in as_completed(futures):
                source_name = futures[future]
                try:
                    odds_data = future.result(timeout=2)  # 2 second timeout per source
                    if odds_data:
                        results.append({
                            'source': source_name,
                            'probability': odds_data['probability'],
                            'odds': odds_data.get('odds'),
                            'timestamp': datetime.now().isoformat()
                        })
                        
                        if fastest_source is None:
                            fastest_source = source_name
                            
                except Exception as e:
                    logger.debug(f"Error from {source_name}: {e}")
        
        if not results:
            return None
        
        # Calculate weighted consensus (more sources = more weight)
        consensus_prob = sum(r['probability'] for r in results) / len(results)
        
        return {
            'consensus_prob': consensus_prob,
            'sources': results,
            'fastest_source': fastest_source,
            'num_sources': len(results)
        }
    
    def _get_opticodds(self, sport: str, teams: Tuple[str, str]) -> Optional[Dict]:
        """
        OpticOdds - FASTEST (sub-second latency)
        200+ sportsbooks, real-time WebSocket available
        """
        if not self.parent.optic_odds_key:
            return None
        
        try:
            # Map to OpticOdds sport format
            sport_map = {
                'basketball_nba': 'basketball/nba',
                'americanfootball_nfl': 'americanfootball/nfl',
                'baseball_mlb': 'baseball/mlb',
                'icehockey_nhl': 'icehockey/nhl'
            }
            
            optic_sport = sport_map.get(sport, sport)
            
            response = requests.get(
                f"https://api.opticodds.com/v3/odds/{optic_sport}",
                headers={'X-API-KEY': self.parent.optic_odds_key},
                timeout=1.5  # Fast timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                # Find matching game and extract odds
                for game in data.get('games', []):
                    if self._teams_match(teams[0], game.get('home_team', '')):
                        # Get consensus from multiple books
                        books_odds = []
                        for book in game.get('odds', {}).get('moneyline', []):
                            if book.get('home'):
                                american_odds = book['home']
                                prob = self._american_to_probability(american_odds)
                                books_odds.append(prob)
                        
                        if books_odds:
                            avg_prob = sum(books_odds) / len(books_odds)
                            return {
                                'probability': avg_prob,
                                'odds': american_odds,
                                'num_books': len(books_odds)
                            }
        except Exception as e:
            logger.debug(f"OpticOdds error: {e}")
        
        return None
    
    def _get_oddsjam(self, sport: str, teams: Tuple[str, str]) -> Optional[Dict]:
        """
        OddsJam - VERY FAST (processes 1M+ odds/second)
        100+ sportsbooks, includes sharp books
        """
        if not self.parent.oddsjam_key:
            return None
        
        try:
            response = requests.get(
                "https://api.oddsjam.com/api/v2/game-odds",
                headers={'X-API-KEY': self.parent.oddsjam_key},
                params={
                    'sport': sport,
                    'market_name': 'moneyline'
                },
                timeout=1.5
            )
            
            if response.status_code == 200:
                data = response.json()
                # Parse and find matching game
                for game in data.get('data', []):
                    if self._teams_match(teams[0], game.get('home_team', '')):
                        # Average across all available books
                        odds_list = []
                        for book_odds in game.get('odds', []):
                            if book_odds.get('selection') == teams[0]:
                                prob = self._american_to_probability(book_odds['price'])
                                odds_list.append(prob)
                        
                        if odds_list:
                            return {
                                'probability': sum(odds_list) / len(odds_list),
                                'odds': book_odds['price']
                            }
        except Exception as e:
            logger.debug(f"OddsJam error: {e}")
        
        return None
    
    def _get_the_odds_api(self, sport: str, teams: Tuple[str, str]) -> Optional[Dict]:
        """
        The Odds API - RELIABLE (10-60 second updates)
        80+ bookmakers, good free tier
        """
        if not self.parent.the_odds_api_key:
            return None
        
        try:
            response = requests.get(
                f"https://api.the-odds-api.com/v4/sports/{sport}/odds",
                params={
                    'apiKey': self.parent.the_odds_api_key,
                    'regions': 'us,us2',
                    'markets': 'h2h',
                    'oddsFormat': 'american'
                },
                timeout=2
            )
            
            if response.status_code == 200:
                games = response.json()
                
                for game in games:
                    if self._teams_match(teams[0], game.get('home_team', '')):
                        # Average across all bookmakers
                        probs = []
                        for bookmaker in game.get('bookmakers', []):
                            for market in bookmaker.get('markets', []):
                                if market['key'] == 'h2h':
                                    for outcome in market['outcomes']:
                                        if outcome['name'] == teams[0]:
                                            prob = self._american_to_probability(outcome['price'])
                                            probs.append(prob)
                        
                        if probs:
                            return {
                                'probability': sum(probs) / len(probs),
                                'odds': outcome['price']
                            }
        except Exception as e:
            logger.debug(f"The Odds API error: {e}")
        
        return None
    
    def _get_betfair(self, sport: str, teams: Tuple[str, str]) -> Optional[Dict]:
        """
        Betfair Exchange - REAL-TIME EXCHANGE
        Peer-to-peer betting exchange with live odds
        """
        if not self.parent.betfair_api_key:
            return None
        
        # Betfair requires OAuth authentication - simplified here
        # In production, implement full Betfair API authentication
        try:
            # This is a placeholder - full implementation needs:
            # 1. OAuth token generation
            # 2. Market ID lookup
            # 3. Exchange API calls
            
            # For now, using a third-party aggregator
            response = requests.get(
                f"https://odds-api.io/api/v1/betfair/{sport}",
                headers={'Authorization': f'Bearer {self.parent.betfair_api_key}'},
                timeout=1.5
            )
            
            if response.status_code == 200:
                data = response.json()
                # Parse Betfair odds format
                for event in data.get('events', []):
                    if self._teams_match(teams[0], event.get('home', '')):
                        # Betfair uses decimal odds
                        decimal_odds = event.get('back_price')
                        if decimal_odds:
                            prob = 1 / decimal_odds
                            return {
                                'probability': prob,
                                'odds': decimal_odds
                            }
        except Exception as e:
            logger.debug(f"Betfair error: {e}")
        
        return None
    
    def _get_sportsgameodds(self, sport: str, teams: Tuple[str, str]) -> Optional[Dict]:
        """
        SportsGameOdds - AFFORDABLE, REAL-TIME
        80+ sportsbooks, WebSocket support
        """
        try:
            # Placeholder for SportsGameOdds API
            # Similar structure to The Odds API
            pass
        except Exception as e:
            logger.debug(f"SportsGameOdds error: {e}")
        
        return None
    
    def _parse_event_description(self, description: str) -> Tuple[Optional[str], Optional[Tuple]]:
        """
        Parse natural language event description into sport and teams
        Example: "Will the Lakers beat the Celtics?" -> ('basketball_nba', ('Lakers', 'Celtics'))
        """
        desc_lower = description.lower()
        
        # Sport detection
        sport_keywords = {
            'basketball_nba': ['lakers', 'celtics', 'warriors', 'nets', 'nba'],
            'americanfootball_nfl': ['cowboys', 'eagles', 'patriots', 'chiefs', 'nfl'],
            'baseball_mlb': ['yankees', 'red sox', 'dodgers', 'mlb'],
            'icehockey_nhl': ['rangers', 'bruins', 'penguins', 'nhl']
        }
        
        detected_sport = None
        for sport, keywords in sport_keywords.items():
            if any(kw in desc_lower for kw in keywords):
                detected_sport = sport
                break
        
        # Team extraction (simplified - needs improvement)
        # In production, use NLP or a comprehensive team database
        teams = self._extract_teams(description)
        
        return detected_sport, teams
    
    def _extract_teams(self, description: str) -> Optional[Tuple[str, str]]:
        """Extract team names from description"""
        # This is simplified - use proper NLP in production
        words = description.split()
        
        team_names = []
        team_keywords = ['Lakers', 'Celtics', 'Warriors', 'Cowboys', 'Eagles', 
                        'Yankees', 'Red Sox', 'Rangers', 'Bruins']
        
        for word in words:
            if word in team_keywords:
                team_names.append(word)
        
        if len(team_names) >= 2:
            return (team_names[0], team_names[1])
        
        return None
    
    def _teams_match(self, query: str, candidate: str) -> bool:
        """Check if team names match"""
        return query.lower() in candidate.lower() or candidate.lower() in query.lower()
    
    def _american_to_probability(self, american_odds: float) -> float:
        """Convert American odds to probability"""
        if american_odds > 0:
            return 100 / (american_odds + 100)
        else:
            return abs(american_odds) / (abs(american_odds) + 100)


class PredictionMarketAggregator:
    """
    Aggregates prediction market odds from Polymarket, Kalshi, etc.
    """
    
    def __init__(self, parent):
        self.parent = parent
    
    def get_multi_source_consensus(self, market_title: str) -> Optional[Dict]:
        """Get consensus from multiple prediction markets"""
        
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(self._get_polymarket, market_title): 'polymarket',
                executor.submit(self._get_kalshi, market_title): 'kalshi',
                executor.submit(self._get_manifold, market_title): 'manifold',
                executor.submit(self._get_finfeed, market_title): 'finfeed'
            }
            
            results = []
            for future in as_completed(futures):
                source = futures[future]
                try:
                    data = future.result(timeout=3)
                    if data:
                        results.append({
                            'source': source,
                            'probability': data['probability'],
                            'volume': data.get('volume', 0)
                        })
                except Exception as e:
                    logger.debug(f"Error from {source}: {e}")
        
        if not results:
            return None
        
        # Weight by volume (higher volume = more reliable)
        total_volume = sum(r['volume'] for r in results)
        if total_volume > 0:
            weighted_prob = sum(
                r['probability'] * (r['volume'] / total_volume) 
                for r in results
            )
        else:
            weighted_prob = sum(r['probability'] for r in results) / len(results)
        
        return {
            'consensus_prob': weighted_prob,
            'sources': results,
            'num_sources': len(results)
        }
    
    def _get_polymarket(self, title: str) -> Optional[Dict]:
        """Get Polymarket odds"""
        try:
            response = requests.get(
                "https://gamma-api.polymarket.com/markets",
                params={'limit': 100, 'active': True},
                timeout=2
            )
            
            if response.status_code == 200:
                markets = response.json()
                
                for market in markets:
                    if self._titles_similar(title, market.get('question', '')):
                        outcomes = market.get('outcomes', [])
                        if outcomes:
                            return {
                                'probability': float(outcomes[0].get('price', 0)),
                                'volume': float(market.get('volume', 0))
                            }
        except Exception as e:
            logger.debug(f"Polymarket error: {e}")
        
        return None
    
    def _get_kalshi(self, title: str) -> Optional[Dict]:
        """Get Kalshi odds (CFTC regulated)"""
        try:
            # Kalshi requires authentication for detailed data
            response = requests.get(
                "https://api.elections.kalshi.com/trade-api/v2/markets",
                params={'status': 'open', 'limit': 100},
                timeout=2
            )
            
            if response.status_code == 200:
                data = response.json()
                markets = data.get('markets', [])
                
                for market in markets:
                    if self._titles_similar(title, market.get('title', '')):
                        # Get yes price
                        yes_price = market.get('yes_bid', 0) / 100  # Kalshi uses cents
                        volume = market.get('volume', 0)
                        
                        return {
                            'probability': yes_price,
                            'volume': volume
                        }
        except Exception as e:
            logger.debug(f"Kalshi error: {e}")
        
        return None
    
    def _get_manifold(self, title: str) -> Optional[Dict]:
        """Get Manifold Markets odds (play money, but useful signal)"""
        try:
            response = requests.get(
                "https://api.manifold.markets/v0/markets",
                params={'limit': 100},
                timeout=2
            )
            
            if response.status_code == 200:
                markets = response.json()
                
                for market in markets:
                    if self._titles_similar(title, market.get('question', '')):
                        prob = market.get('probability', 0)
                        volume = market.get('volume', 0)
                        
                        return {
                            'probability': prob,
                            'volume': volume
                        }
        except Exception as e:
            logger.debug(f"Manifold error: {e}")
        
        return None
    
    def _get_finfeed(self, title: str) -> Optional[Dict]:
        """
        FinFeedAPI - Unified prediction market API
        Aggregates Polymarket, Kalshi, Myriad, Manifold
        """
        # Requires paid API key
        # Placeholder for implementation
        return None
    
    def _titles_similar(self, title1: str, title2: str) -> bool:
        """Check if market titles are similar enough"""
        # Simple word overlap check
        words1 = set(title1.lower().split())
        words2 = set(title2.lower().split())
        
        # Remove common words
        stop_words = {'will', 'the', 'a', 'an', 'be', 'in', 'on', 'at', 'to', 'for'}
        words1 = words1 - stop_words
        words2 = words2 - stop_words
        
        if not words1 or not words2:
            return False
        
        # Calculate Jaccard similarity
        intersection = len(words1 & words2)
        union = len(words1 | words2)
        
        similarity = intersection / union if union > 0 else 0
        
        return similarity > 0.5  # 50% word overlap threshold


class CryptoDataAggregator:
    """
    Aggregates real-time crypto data for price prediction markets
    """
    
    def __init__(self, parent):
        self.parent = parent
    
    def get_multi_source_consensus(self, market_title: str) -> Optional[Dict]:
        """
        For crypto price prediction markets
        Example: "Will Bitcoin be above $100k on Dec 31?"
        """
        # Extract crypto symbol and target price
        crypto_info = self._parse_crypto_market(market_title)
        if not crypto_info:
            return None
        
        # Get current price and technical indicators
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = {
                executor.submit(self._get_coinapi_data, crypto_info['symbol']): 'coinapi',
                executor.submit(self._get_coingecko_data, crypto_info['symbol']): 'coingecko',
                executor.submit(self._get_technical_signals, crypto_info['symbol']): 'taapi'
            }
            
            price_data = []
            technical_signals = None
            
            for future in as_completed(futures):
                source = futures[future]
                try:
                    data = future.result(timeout=2)
                    if source == 'taapi':
                        technical_signals = data
                    elif data:
                        price_data.append(data)
                except Exception as e:
                    logger.debug(f"Error from {source}: {e}")
        
        if not price_data:
            return None
        
        # Calculate probability based on current price vs target
        avg_price = sum(d['price'] for d in price_data) / len(price_data)
        target_price = crypto_info['target_price']
        
        # Simple probability model (can be enhanced)
        if crypto_info['direction'] == 'above':
            # If current price is already above target, high probability
            if avg_price >= target_price:
                base_prob = 0.75
            else:
                # Calculate based on distance
                distance_ratio = avg_price / target_price
                base_prob = distance_ratio * 0.5
        else:
            # Below logic
            if avg_price <= target_price:
                base_prob = 0.75
            else:
                distance_ratio = target_price / avg_price
                base_prob = distance_ratio * 0.5
        
        # Adjust based on technical signals
        if technical_signals:
            if technical_signals.get('trend') == 'bullish':
                base_prob += 0.1
            elif technical_signals.get('trend') == 'bearish':
                base_prob -= 0.1
        
        # Clamp probability
        probability = max(0.1, min(0.9, base_prob))
        
        return {
            'consensus_prob': probability,
            'current_price': avg_price,
            'target_price': target_price,
            'sources': price_data,
            'technical_signals': technical_signals
        }
    
    def _get_coinapi_data(self, symbol: str) -> Optional[Dict]:
        """CoinAPI - millisecond latency, 400+ exchanges"""
        if not self.parent.coinapi_key:
            return None
        
        try:
            response = requests.get(
                f"https://rest.coinapi.io/v1/exchangerate/{symbol}/USD",
                headers={'X-CoinAPI-Key': self.parent.coinapi_key},
                timeout=1.5
            )
            
            if response.status_code == 200:
                data = response.json()
                return {
                    'price': data['rate'],
                    'source': 'coinapi'
                }
        except Exception as e:
            logger.debug(f"CoinAPI error: {e}")
        
        return None
    
    def _get_coingecko_data(self, symbol: str) -> Optional[Dict]:
        """CoinGecko - reliable, free tier available"""
        try:
            # Map symbol to CoinGecko ID
            symbol_map = {
                'BTC': 'bitcoin',
                'ETH': 'ethereum',
                'SOL': 'solana',
                'ADA': 'cardano',
                'DOT': 'polkadot',
                'DOGE': 'dogecoin',
                'MATIC': 'polygon',
                'AVAX': 'avalanche-2'
            }
            
            coin_id = symbol_map.get(symbol.upper(), symbol.lower())
            
            headers = {}
            if self.parent.coingecko_key:
                headers['x-cg-pro-api-key'] = self.parent.coingecko_key
            
            response = requests.get(
                f"https://api.coingecko.com/api/v3/simple/price",
                params={
                    'ids': coin_id,
                    'vs_currencies': 'usd',
                    'include_24hr_vol': 'true',
                    'include_24hr_change': 'true'
                },
                headers=headers,
                timeout=2
            )
            
            if response.status_code == 200:
                data = response.json()
                if coin_id in data:
                    return {
                        'price': data[coin_id]['usd'],
                        'volume_24h': data[coin_id].get('usd_24h_vol', 0),
                        'change_24h': data[coin_id].get('usd_24h_change', 0),
                        'source': 'coingecko'
                    }
        except Exception as e:
            logger.debug(f"CoinGecko error: {e}")
        
        return None
    
    def _get_technical_signals(self, symbol: str) -> Optional[Dict]:
        """Get technical indicators from TAAPI"""
        # Placeholder - would implement TAAPI.io calls
        # Returns RSI, MACD, trend signals
        return None
    
    def _parse_crypto_market(self, title: str) -> Optional[Dict]:
        """
        Parse crypto market title
        Example: "Will Bitcoin be above $100k on Dec 31?"
        Returns: {'symbol': 'BTC', 'target_price': 100000, 'direction': 'above'}
        """
        title_lower = title.lower()
        
        # Extract crypto symbol
        crypto_map = {
            'bitcoin': 'BTC',
            'btc': 'BTC',
            'ethereum': 'ETH',
            'eth': 'ETH',
            'solana': 'SOL',
            'sol': 'SOL'
        }
        
        symbol = None
        for name, sym in crypto_map.items():
            if name in title_lower:
                symbol = sym
                break
        
        if not symbol:
            return None
        
        # Extract target price
        import re
        price_match = re.search(r'\$?(\d+(?:,\d{3})*(?:\.\d+)?)[kK]?', title)
        if price_match:
            price_str = price_match.group(1).replace(',', '')
            target_price = float(price_str)
            
            # Handle 'k' suffix
            if 'k' in title_lower[price_match.end():price_match.end()+2]:
                target_price *= 1000
        else:
            return None
        
        # Determine direction
        direction = 'above' if 'above' in title_lower or 'over' in title_lower else 'below'
        
        return {
            'symbol': symbol,
            'target_price': target_price,
            'direction': direction
        }


# Example usage
if __name__ == "__main__":
    # Configuration
    config = {
        'api_keys': {
            'optic_odds': 'your_key_here',
            'oddsjam': 'your_key_here',
            'the_odds_api': 'your_key_here',
            'betfair': 'your_key_here',
            'kalshi': 'your_key_here',
            'coinapi': 'your_key_here',
            'coingecko': None  # Free tier
        }
    }
    
    aggregator = MultiSourceOddsAggregator(config)
    
    # Test sports odds
    result = aggregator.get_consensus_odds(
        "Will the Lakers beat the Celtics?",
        "sports"
    )
    
    if result:
        print(f"Consensus probability: {result['consensus_prob']:.2%}")
        print(f"Fastest source: {result['fastest_source']}")
        print(f"Latency: {result['latency_ms']:.0f}ms")
        print(f"Sources used: {result['num_sources']}")
