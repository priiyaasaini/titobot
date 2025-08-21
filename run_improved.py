#!/usr/bin/env python3
"""
Simple launcher for TitoBot v2.0 with integrated file server
This serves the HTML file through the same server to avoid CORS issues
"""

import os
import sys
import webbrowser
import time
import threading
from aiohttp import web
from aiohttp_cors import setup, ResourceOptions
import asyncio

# Import the improved bot
from improved_bot import ImprovedBotAPI

def open_browser():
    """Open browser after a short delay"""
    time.sleep(2)  # Wait for server to start
    webbrowser.open('http://localhost:8082/improved.html')
    print("\n[OK] Browser opened! If it didn't open automatically, go to:")
    print("   http://localhost:8082/improved.html")

class IntegratedServer(ImprovedBotAPI):
    """Extended server that also serves the HTML file"""
    
    def create_app(self):
        """Create web application with HTML serving"""
        app = web.Application()
        
        # Add API routes
        app.router.add_post('/api/chat', self.handle_chat)
        app.router.add_post('/api/feedback', self.handle_feedback)
        app.router.add_get('/api/metrics/{domain}', self.handle_metrics)
        app.router.add_post('/api/clear-cache', self.handle_clear_cache)
        app.router.add_post('/api/initialize', self.handle_initialize)
        
        # Serve the improved.html directly at root
        async def serve_html(request):
            html_path = os.path.join(os.path.dirname(__file__), 'frontend', 'improved.html')
            if os.path.exists(html_path):
                with open(html_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                return web.Response(text=content, content_type='text/html')
            return web.Response(text="improved.html not found", status=404)
        
        app.router.add_get('/', serve_html)
        app.router.add_get('/improved.html', serve_html)
        
        # Serve other frontend files
        frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
        if os.path.exists(frontend_path):
            app.router.add_static('/frontend/', path=frontend_path, name='frontend')
        
        # Setup CORS with permissive settings for local development
        cors = setup(app, defaults={
            "*": ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"]
            )
        })
        
        for route in list(app.router.routes()):
            cors.add(route)
        
        return app

def main():
    """Main entry point"""
    print("""
============================================
      TitoBot v2.0 - Enhanced Edition       
         With Integrated Web Server          
============================================
    """)
    
    # Start browser opening in background
    browser_thread = threading.Thread(target=open_browser, daemon=True)
    browser_thread.start()
    
    # Create and run server
    server = IntegratedServer()
    app = server.create_app()
    
    print("[>] Starting server on http://localhost:8082")
    print("[>] Serving improved.html directly")
    print("[>] Opening browser in 2 seconds...")
    print("\n" + "="*50)
    print("Server is running! Press Ctrl+C to stop")
    print("="*50 + "\n")
    
    try:
        web.run_app(app, host='0.0.0.0', port=8082, print=False)
    except KeyboardInterrupt:
        print("\n\n[!] Server stopped. Goodbye!")
        sys.exit(0)

if __name__ == '__main__':
    main()