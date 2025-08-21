"""
TitoBot Web Server
Provides REST API and WebSocket endpoints for TitoBot
"""

from aiohttp import web
import aiohttp_cors
import asyncio
import json
import logging
from typing import Dict
import yaml
from pathlib import Path

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from titobot_main import TitoBot

logger = logging.getLogger(__name__)


class TitoBotServer:
    """Web server for TitoBot API"""
    
    def __init__(self, config_path: str = "titobot_config.yaml"):
        self.bot = TitoBot(config_path)
        self.config = self.bot.config
        self.app = web.Application()
        self.setup_routes()
        self.setup_cors()
    
    def setup_routes(self):
        """Setup API routes"""
        self.app.router.add_get('/', self.handle_index)
        self.app.router.add_get('/health', self.handle_health)
        self.app.router.add_get('/status', self.handle_status)
        self.app.router.add_post('/index', self.handle_index_website)
        self.app.router.add_post('/chat', self.handle_chat)
        self.app.router.add_post('/search', self.handle_search)
        self.app.router.add_delete('/clear', self.handle_clear)
        self.app.router.add_get('/ws', self.handle_websocket)
    
    def setup_cors(self):
        """Setup CORS for the application"""
        cors = aiohttp_cors.setup(self.app, defaults={
            "*": aiohttp_cors.ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*"
            )
        })
        
        for route in list(self.app.router.routes()):
            cors.add(route)
    
    async def handle_index(self, request):
        """Handle root endpoint"""
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>TitoBot API</title>
            <style>
                body { font-family: Arial, sans-serif; margin: 40px; background: #f5f5f5; }
                .container { max-width: 800px; margin: 0 auto; background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
                h1 { color: #333; }
                .endpoint { background: #f8f9fa; padding: 15px; margin: 10px 0; border-radius: 5px; border-left: 4px solid #007bff; }
                .method { font-weight: bold; color: #28a745; }
                code { background: #e9ecef; padding: 2px 6px; border-radius: 3px; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>🤖 TitoBot API</h1>
                <p>Transform static websites into intelligent conversational platforms</p>
                
                <h2>Available Endpoints:</h2>
                
                <div class="endpoint">
                    <span class="method">GET</span> <code>/health</code>
                    <p>Check server health status</p>
                </div>
                
                <div class="endpoint">
                    <span class="method">GET</span> <code>/status</code>
                    <p>Get current bot status and configuration</p>
                </div>
                
                <div class="endpoint">
                    <span class="method">POST</span> <code>/index</code>
                    <p>Index a website for conversational access</p>
                    <p>Body: <code>{ "url": "https://example.com" }</code></p>
                </div>
                
                <div class="endpoint">
                    <span class="method">POST</span> <code>/chat</code>
                    <p>Send a chat message and get AI response</p>
                    <p>Body: <code>{ "query": "Your question", "conversation_id": "optional-id" }</code></p>
                </div>
                
                <div class="endpoint">
                    <span class="method">POST</span> <code>/search</code>
                    <p>Search indexed content</p>
                    <p>Body: <code>{ "query": "search terms", "n_results": 5 }</code></p>
                </div>
                
                <div class="endpoint">
                    <span class="method">DELETE</span> <code>/clear</code>
                    <p>Clear the current index</p>
                </div>
                
                <div class="endpoint">
                    <span class="method">WebSocket</span> <code>/ws</code>
                    <p>WebSocket for streaming chat responses</p>
                </div>
            </div>
        </body>
        </html>
        """
        return web.Response(text=html, content_type='text/html')
    
    async def handle_health(self, request):
        """Health check endpoint"""
        return web.json_response({
            'status': 'healthy',
            'service': 'TitoBot'
        })
    
    async def handle_status(self, request):
        """Get bot status"""
        status = self.bot.get_status()
        return web.json_response(status)
    
    async def handle_index_website(self, request):
        """Handle website indexing"""
        try:
            data = await request.json()
            url = data.get('url')
            
            if not url:
                return web.json_response(
                    {'error': 'URL is required'},
                    status=400
                )
            
            # Index website
            result = await self.bot.index_website(url)
            
            if result.get('status') == 'error':
                return web.json_response(result, status=500)
            
            return web.json_response(result)
            
        except Exception as e:
            logger.error(f"Error indexing website: {str(e)}")
            return web.json_response(
                {'error': str(e)},
                status=500
            )
    
    async def handle_chat(self, request):
        """Handle chat request"""
        try:
            data = await request.json()
            query = data.get('query')
            conversation_id = data.get('conversation_id')
            
            if not query:
                return web.json_response(
                    {'error': 'Query is required'},
                    status=400
                )
            
            # Get response
            response = self.bot.chat(query, conversation_id)
            
            if 'error' in response and 'response' not in response:
                return web.json_response(response, status=400)
            
            return web.json_response(response)
            
        except Exception as e:
            logger.error(f"Error in chat: {str(e)}")
            return web.json_response(
                {'error': str(e)},
                status=500
            )
    
    async def handle_search(self, request):
        """Handle search request"""
        try:
            data = await request.json()
            query = data.get('query')
            n_results = data.get('n_results', 5)
            
            if not query:
                return web.json_response(
                    {'error': 'Query is required'},
                    status=400
                )
            
            # Search
            results = self.bot.search(query, n_results)
            return web.json_response(results)
            
        except Exception as e:
            logger.error(f"Error in search: {str(e)}")
            return web.json_response(
                {'error': str(e)},
                status=500
            )
    
    async def handle_clear(self, request):
        """Handle clear index request"""
        try:
            self.bot.clear_index()
            return web.json_response({
                'status': 'success',
                'message': 'Index cleared successfully'
            })
        except Exception as e:
            logger.error(f"Error clearing index: {str(e)}")
            return web.json_response(
                {'error': str(e)},
                status=500
            )
    
    async def handle_websocket(self, request):
        """Handle WebSocket connections for streaming chat"""
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                    
                    if data.get('type') == 'chat':
                        query = data.get('query')
                        conversation_id = data.get('conversation_id')
                        
                        # Stream response
                        for chunk in self.bot.stream_chat(query, conversation_id):
                            await ws.send_str(json.dumps(chunk))
                    
                    elif data.get('type') == 'ping':
                        await ws.send_str(json.dumps({'type': 'pong'}))
                        
                except Exception as e:
                    await ws.send_str(json.dumps({
                        'type': 'error',
                        'error': str(e)
                    }))
            
            elif msg.type == web.WSMsgType.ERROR:
                logger.error(f'WebSocket error: {ws.exception()}')
        
        return ws
    
    def run(self):
        """Run the server"""
        host = self.config.get('server', {}).get('host', '0.0.0.0')
        port = self.config.get('server', {}).get('port', 8080)
        
        logger.info(f"Starting TitoBot server on {host}:{port}")
        web.run_app(self.app, host=host, port=port)


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='TitoBot Web Server')
    parser.add_argument('--config', default='titobot_config.yaml',
                       help='Path to configuration file')
    
    args = parser.parse_args()
    
    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Start server
    server = TitoBotServer(args.config)
    server.run()


if __name__ == "__main__":
    main()