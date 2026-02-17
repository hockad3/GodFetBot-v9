"""
FIX PYTHON & PIP - Diagnostic and Repair Script
Run this if you get "pip is not recognized" error
"""

import os
import sys
import subprocess
import winreg
from pathlib import Path

def print_header(text):
    print("\n" + "=" * 70)
    print(f"  {text}")
    print("=" * 70 + "\n")

def check_python():
    """Check if Python is working"""
    print_header("Checking Python Installation")
    
    try:
        version = sys.version_info
        python_path = sys.executable
        
        print(f"✅ Python is working!")
        print(f"   Version: {version.major}.{version.minor}.{version.micro}")
        print(f"   Location: {python_path}")
        return True
    except:
        print("❌ Python is not working properly")
        return False

def find_python_installations():
    """Find all Python installations on Windows"""
    print_header("Searching for Python Installations")
    
    installations = []
    
    # Check common installation paths
    common_paths = [
        os.path.expanduser("~\\AppData\\Local\\Programs\\Python"),
        "C:\\Python39",
        "C:\\Python310",
        "C:\\Python311",
        "C:\\Python312",
        "C:\\Program Files\\Python39",
        "C:\\Program Files\\Python310",
        "C:\\Program Files\\Python311",
        "C:\\Program Files\\Python312",
    ]
    
    for base_path in common_paths:
        if os.path.exists(base_path):
            # Check if python.exe exists
            python_exe = os.path.join(base_path, "python.exe")
            if os.path.exists(python_exe):
                installations.append(base_path)
                print(f"✅ Found: {base_path}")
    
    # Check Windows Registry
    try:
        key_path = r"SOFTWARE\Python\PythonCore"
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path)
        
        i = 0
        while True:
            try:
                version = winreg.EnumKey(key, i)
                version_key = winreg.OpenKey(key, version + r"\InstallPath")
                path, _ = winreg.QueryValueEx(version_key, "")
                if path and os.path.exists(path):
                    if path not in installations:
                        installations.append(path)
                        print(f"✅ Found (Registry): {path}")
                winreg.CloseKey(version_key)
                i += 1
            except WindowsError:
                break
        winreg.CloseKey(key)
    except:
        pass
    
    if not installations:
        print("❌ No Python installations found")
    
    return installations

def test_pip(python_path):
    """Test if pip works with a specific Python installation"""
    try:
        result = subprocess.run(
            [python_path, "-m", "pip", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        
        if result.returncode == 0:
            return True, result.stdout.strip()
        else:
            return False, result.stderr.strip()
    except Exception as e:
        return False, str(e)

def install_dependencies_direct(python_path):
    """Install dependencies using python -m pip"""
    print_header("Installing Dependencies with python -m pip")
    
    packages = ["requests", "scikit-learn", "numpy"]
    
    for package in packages:
        print(f"\n📦 Installing {package}...")
        
        try:
            result = subprocess.run(
                [python_path, "-m", "pip", "install", package],
                capture_output=True,
                text=True,
                timeout=300
            )
            
            if result.returncode == 0:
                print(f"✅ {package} installed successfully")
            else:
                print(f"❌ {package} installation failed")
                print(result.stderr)
                
                # Try with --user flag
                print(f"   Trying with --user flag...")
                result = subprocess.run(
                    [python_path, "-m", "pip", "install", "--user", package],
                    capture_output=True,
                    text=True,
                    timeout=300
                )
                
                if result.returncode == 0:
                    print(f"✅ {package} installed with --user flag")
                else:
                    print(f"❌ Still failed")
                    
        except Exception as e:
            print(f"❌ Error installing {package}: {e}")

def create_run_script(python_path):
    """Create batch files that use the correct Python path"""
    print_header("Creating Custom Run Scripts")
    
    bot_dir = r"C:\Users\hockad\Downloads\GodFetBot"
    
    # Create RUN_BOT.bat
    run_bot_content = f"""@echo off
cd /d "{bot_dir}"
"{python_path}" polymarket_super_bot.py
pause
"""
    
    with open("RUN_BOT.bat", "w") as f:
        f.write(run_bot_content)
    print("✅ Created RUN_BOT.bat")
    
    # Create TEST_API.bat
    test_api_content = f"""@echo off
cd /d "{bot_dir}"
"{python_path}" test_api_keys.py
pause
"""
    
    with open("TEST_API.bat", "w") as f:
        f.write(test_api_content)
    print("✅ Created TEST_API.bat")
    
    # Create SIMULATE.bat
    simulate_content = f"""@echo off
cd /d "{bot_dir}"
"{python_path}" simulate.py
pause
"""
    
    with open("SIMULATE.bat", "w") as f:
        f.write(simulate_content)
    print("✅ Created SIMULATE.bat")
    
    print("\n📝 Usage:")
    print("   • Double-click RUN_BOT.bat to start the bot")
    print("   • Double-click TEST_API.bat to test API keys")
    print("   • Double-click SIMULATE.bat to run simulation")

def main():
    print("\n" + "=" * 70)
    print("  🔧 PYTHON & PIP FIX TOOL")
    print("=" * 70)
    print("\nThis tool will:")
    print("  1. Check your Python installation")
    print("  2. Find all Python installations")
    print("  3. Test pip functionality")
    print("  4. Install dependencies directly")
    print("  5. Create custom run scripts")
    print("=" * 70)
    
    input("\nPress ENTER to start...\n")
    
    # Check if Python is working (we're running in it!)
    if not check_python():
        print("\n❌ Critical error - Python not working")
        input("Press ENTER to exit...")
        return
    
    python_path = sys.executable
    print(f"\n🐍 Using Python at: {python_path}")
    
    # Test pip
    print_header("Testing pip")
    
    pip_works, pip_output = test_pip(python_path)
    
    if pip_works:
        print(f"✅ pip is working!")
        print(f"   {pip_output}")
    else:
        print(f"❌ pip is not working")
        print(f"   Error: {pip_output}")
        print("\n🔧 Will try to install packages anyway...")
    
    input("\nPress ENTER to install dependencies...\n")
    
    # Install dependencies
    install_dependencies_direct(python_path)
    
    input("\nPress ENTER to create custom run scripts...\n")
    
    # Create custom batch files
    create_run_script(python_path)
    
    # Final test
    print_header("Final Verification")
    
    print("Testing if packages were installed...")
    
    packages_ok = True
    for package in ["requests", "sklearn", "numpy"]:
        try:
            if package == "sklearn":
                __import__("sklearn")
            else:
                __import__(package)
            print(f"✅ {package} - OK")
        except ImportError:
            print(f"❌ {package} - MISSING")
            packages_ok = False
    
    print("\n" + "=" * 70)
    
    if packages_ok:
        print("  ✅ SUCCESS! Everything is ready!")
    else:
        print("  ⚠️  PARTIAL SUCCESS - Some packages missing")
    
    print("=" * 70)
    
    print("\n📋 NEXT STEPS:\n")
    
    if packages_ok:
        print("1. Close this window")
        print("2. Double-click RUN_BOT.bat to start the bot")
        print("   OR")
        print("   Double-click TEST_API.bat to test API keys first")
        print("   OR")
        print("   Double-click SIMULATE.bat to run simulation")
    else:
        print("⚠️  Manual Installation Needed:")
        print(f'\n1. Open Command Prompt and run:')
        print(f'   "{python_path}" -m pip install requests')
        print(f'   "{python_path}" -m pip install scikit-learn')
        print(f'   "{python_path}" -m pip install numpy')
        print("\n2. Then use the .bat files created above")
    
    print("\n💡 TIP: If nothing works, reinstall Python from python.org")
    print("         Make sure to check 'Add Python to PATH' during install!")
    
    input("\n\nPress ENTER to exit...")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ Cancelled by user")
        input("Press ENTER to exit...")
    except Exception as e:
        print(f"\n\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
        input("Press ENTER to exit...")
