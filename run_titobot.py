#!/usr/bin/env python
"""
TitoBot Runner - Simplified version that works with available packages
"""

import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def check_requirements():
    """Check which packages are available"""
    required = {
        'aiohttp': False,
        'beautifulsoup4': False,
        'anthropic': False,
        'chromadb': False
    }
    
    try:
        import aiohttp
        required['aiohttp'] = True
    except ImportError:
        pass
    
    try:
        from bs4 import BeautifulSoup
        required['beautifulsoup4'] = True
    except ImportError:
        pass
    
    try:
        import anthropic
        required['anthropic'] = True
    except ImportError:
        pass
    
    try:
        import chromadb
        required['chromadb'] = True
    except ImportError:
        pass
    
    print("Package Status:")
    print("-" * 40)
    for pkg, status in required.items():
        status_str = "✓ Installed" if status else "✗ Missing"
        print(f"{pkg:20} {status_str}")
    print("-" * 40)
    
    return all(required.values())

def run_simplified_bot():
    """Run a simplified version of TitoBot with available packages"""
    from api.server import TitoBotAPI
    
    print("\nStarting TitoBot API Server...")
    print("Note: Some features may be limited due to missing packages")
    
    api = TitoBotAPI()
    api.run()

if __name__ == "__main__":
    print("TitoBot Launcher")
    print("=" * 40)
    
    if check_requirements():
        print("\nAll core requirements satisfied!")
        run_simplified_bot()
    else:
        print("\nSome packages are missing.")
        print("The bot will run with limited functionality.")
        print("\nTo install missing packages:")
        print("pip install <package_name>")
        
        response = input("\nContinue anyway? (y/n): ")
        if response.lower() == 'y':
            try:
                run_simplified_bot()
            except Exception as e:
                print(f"\nError: {e}")
                print("\nPlease install missing packages and try again.")