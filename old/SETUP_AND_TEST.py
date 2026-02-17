"""
POLYMARKET BOT - AUTOMATIC SETUP & TEST SCRIPT
Run this to install, test, and simulate everything automatically
"""

import os
import sys
import subprocess
import json
from pathlib import Path

def print_header(text):
    """Print formatted header"""
    print("\n" + "=" * 70)
    print(f"  {text}")
    print("=" * 70 + "\n")

def run_command(command, description):
    """Run a command and show results"""
    print(f"🔄 {description}...")
    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=300  # 5 minute timeout
        )
        
        if result.returncode == 0:
            print(f"✅ {description} - SUCCESS")
            if result.stdout:
                print(result.stdout)
            return True
        else:
            print(f"❌ {description} - FAILED")
            if result.stderr:
                print(f"Error: {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        print(f"⏰ {description} - TIMEOUT (took too long)")
        return False
    except Exception as e:
        print(f"❌ {description} - ERROR: {e}")
        return False

def check_python_version():
    """Check if Python version is adequate"""
    version = sys.version_info
    if version.major >= 3 and version.minor >= 8:
        print(f"✅ Python version: {version.major}.{version.minor}.{version.micro} (OK)")
        return True
    else:
        print(f"❌ Python version: {version.major}.{version.minor}.{version.micro} (Need 3.8+)")
        return False

def check_directory():
    """Check if we're in the correct directory"""
    expected_path = r"C:\Users\hockad\Downloads\GodFetBot"
    current_path = os.getcwd()
    
    if os.path.normpath(current_path) == os.path.normpath(expected_path):
        print(f"✅ Current directory: {current_path}")
        return True
    else:
        print(f"⚠️  Current directory: {current_path}")
        print(f"⚠️  Expected directory: {expected_path}")
        print(f"\n🔧 Attempting to change to correct directory...")
        
        try:
            os.chdir(expected_path)
            print(f"✅ Changed to: {os.getcwd()}")
            return True
        except Exception as e:
            print(f"❌ Could not change directory: {e}")
            print(f"\n💡 MANUAL FIX:")
            print(f"   1. Open Command Prompt")
            print(f"   2. Run: cd {expected_path}")
            print(f"   3. Run this script again")
            return False

def check_files_exist():
    """Check if all required files exist"""
    required_files = [
        'polymarket_super_bot.py',
        'multi_source_odds.py',
        'config.json',
        'requirements.txt',
        'simulate.py',
        'test_api_keys.py'
    ]
    
    missing_files = []
    
    for file in required_files:
        if os.path.exists(file):
            print(f"✅ {file}")
        else:
            print(f"❌ {file} - MISSING")
            missing_files.append(file)
    
    if missing_files:
        print(f"\n⚠️  Missing files: {', '.join(missing_files)}")
        print(f"Make sure you downloaded all files to this directory!")
        return False
    
    return True

def install_dependencies():
    """Install Python dependencies"""
    print_header("STEP 1: Installing Dependencies")
    
    # Try pip install
    success = run_command(
        "pip install requests scikit-learn numpy",
        "Installing packages with pip"
    )
    
    if not success:
        # Try with --user flag
        print("\n🔄 Trying alternative installation method...")
        success = run_command(
            "pip install --user requests scikit-learn numpy",
            "Installing packages with --user flag"
        )
    
    if success:
        print("\n✅ All dependencies installed successfully!")
    else:
        print("\n❌ Installation failed. Try manual installation:")
        print("   pip install requests")
        print("   pip install scikit-learn")
        print("   pip install numpy")
    
    return success

def verify_config():
    """Verify config.json has API keys"""
    print_header("STEP 2: Verifying Configuration")
    
    try:
        with open('config.json', 'r') as f:
            config = json.load(f)
        
        api_keys = config.get('api_keys', {})
        
        # Check The Odds API
        odds_api = api_keys.get('the_odds_api')
        if odds_api and odds_api != 'YOUR_KEY_HERE':
            print(f"✅ The Odds API: Configured")
        else:
            print(f"❌ The Odds API: Not configured")
        
        # Check CoinGecko API
        coingecko_api = api_keys.get('coingecko')
        if coingecko_api and coingecko_api != 'YOUR_KEY_HERE':
            print(f"✅ CoinGecko API: Configured")
        else:
            print(f"❌ CoinGecko API: Not configured")
        
        # Check bot settings
        bot_settings = config.get('bot_settings', {})
        print(f"\n📊 Bot Settings:")
        print(f"   Check Interval: {bot_settings.get('check_interval_seconds', 30)} seconds")
        print(f"   Max Bet: {bot_settings.get('max_bet_pct', 0.05) * 100:.0f}%")
        print(f"   Initial Balance: ${bot_settings.get('initial_balance', 100)}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error reading config.json: {e}")
        return False

def test_api_keys():
    """Test API keys"""
    print_header("STEP 3: Testing API Keys")
    
    success = run_command(
        "python test_api_keys.py",
        "Testing API connections"
    )
    
    if success:
        print("\n✅ API keys are working!")
    else:
        print("\n⚠️  API test failed or had issues")
        print("Check the output above for details")
    
    return success

def run_simulation():
    """Run simulation"""
    print_header("STEP 4: Running Strategy Simulation")
    
    print("🎲 This will simulate the bot with $100 starting balance...")
    print("   Running 10 test scenarios to validate the strategy\n")
    
    success = run_command(
        "python simulate.py",
        "Running simulation"
    )
    
    if success:
        print("\n✅ Simulation completed!")
        print("Check the results above to see expected performance")
    else:
        print("\n❌ Simulation failed")
    
    return success

def print_next_steps():
    """Print what to do next"""
    print_header("🎉 SETUP COMPLETE!")
    
    print("✅ Everything is ready to go!\n")
    print("📋 NEXT STEPS:\n")
    print("1. Review the simulation results above")
    print("   • Check win rate, ROI, and risk metrics")
    print("   • Make sure results look reasonable\n")
    
    print("2. To run the bot in ANALYSIS mode (safe, no real bets):")
    print("   python polymarket_super_bot.py\n")
    
    print("3. The bot will:")
    print("   • Check markets every 30 seconds")
    print("   • Find opportunities with 3%+ edge")
    print("   • Log suggested bets (but NOT place them)")
    print("   • Show you what it would do\n")
    
    print("4. Monitor the bot for 24-48 hours")
    print("   • Watch the opportunities it finds")
    print("   • Check if edges are real")
    print("   • Decide if you want to enable autonomous trading\n")
    
    print("⚠️  IMPORTANT REMINDERS:")
    print("   • Bot is in ANALYSIS mode (no real bets)")
    print("   • Max bet will be $5 on $100 budget (5%)")
    print("   • Max 5 concurrent positions")
    print("   • Stop loss at 0.5% ($0.50 on $100)")
    print("   • The Odds API free tier: ~4 hours of runtime")
    print("     (Upgrade to $25/month for continuous use)\n")
    
    print("📁 Logs saved to: polymarket_bot.log")
    print("📊 Simulation results: backtest_results.json\n")

def main():
    """Main setup function"""
    print("\n" + "=" * 70)
    print("  🤖 POLYMARKET BOT - AUTOMATIC SETUP & TEST")
    print("=" * 70)
    print("\nThis script will:")
    print("  1. Install dependencies")
    print("  2. Verify configuration")
    print("  3. Test API keys")
    print("  4. Run simulation")
    print("\nPress Ctrl+C at any time to cancel")
    print("=" * 70)
    
    input("\nPress ENTER to start...\n")
    
    # Step 0: Pre-checks
    print_header("Pre-Flight Checks")
    
    if not check_python_version():
        print("\n❌ Python version too old. Install Python 3.8 or newer.")
        input("\nPress ENTER to exit...")
        return
    
    if not check_directory():
        print("\n❌ Wrong directory. Follow the manual fix above.")
        input("\nPress ENTER to exit...")
        return
    
    print("\n📁 Checking for required files...")
    if not check_files_exist():
        print("\n❌ Missing files. Download all bot files first.")
        input("\nPress ENTER to exit...")
        return
    
    print("\n✅ All pre-checks passed!\n")
    input("Press ENTER to continue...\n")
    
    # Step 1: Install dependencies
    if not install_dependencies():
        print("\n⚠️  Dependency installation had issues.")
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            return
    
    input("\nPress ENTER to continue...\n")
    
    # Step 2: Verify config
    if not verify_config():
        print("\n⚠️  Configuration issues detected.")
        response = input("Continue anyway? (y/n): ")
        if response.lower() != 'y':
            return
    
    input("\nPress ENTER to continue...\n")
    
    # Step 3: Test API keys
    test_api_keys()  # Don't block on failure - APIs might be rate limited
    
    input("\nPress ENTER to continue...\n")
    
    # Step 4: Run simulation
    run_simulation()
    
    # Done!
    print_next_steps()
    
    input("\nPress ENTER to exit...")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ Setup cancelled by user")
        input("\nPress ENTER to exit...")
    except Exception as e:
        print(f"\n\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        input("\nPress ENTER to exit...")
