#!/usr/bin/env python
"""
TitoBot Quick Start Script
Run this file to start the TitoBot server
"""

import os
import sys
import subprocess

def main():
    print("=" * 50)
    print("     STARTING TITOBOT v2.0 SERVER")
    print("=" * 50)
    print()
    print("Starting server...")
    print("Once started, open: http://localhost:8080/fast.html")
    print()
    print("Press Ctrl+C to stop the server")
    print("-" * 50)
    
    try:
        # Change to current directory
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
        
        # Run the fast optimized bot
        subprocess.run([sys.executable, "fast_bot.py"])
        
    except KeyboardInterrupt:
        print("\n\nServer stopped by user.")
    except Exception as e:
        print(f"\nError starting server: {e}")
        print("\nMake sure you have all required packages installed:")
        print("  pip install aiohttp aiohttp-cors beautifulsoup4 chromadb google-generativeai")
        input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()