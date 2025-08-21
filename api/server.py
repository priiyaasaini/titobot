"""
TitoBot API Server
RESTful API for the TitoBot chatbot system
"""

from aiohttp import web
from aiohttp_cors import setup, ResourceOptions
import json
import asyncio
from typing import Dict, Optional
from datetime import datetime
import os
import sys

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.chatbot import TitoBot, TitoBotManager, ChatResponse
from core.claude_client import ClaudeConfig


class TitoBotAPI:
    """API server for TitoBot"""
    
    def __init__(self, config_path: Optional[str] = None):
        self.bot_manager = TitoBotManager()
        self.config = self._load_config(config_path)
        self.active_sessions = {}
    
    def _load_config(self, config_path: Optional[str]) -> Dict:
        """Load API configuration"""
        
        default_config = {
            'host': '0.0.0.0',
            'port': 8080,
            'cors_origins': ['*'],
            'rate_limit': 100,
            'max_bots': 10,
            'session_timeout': 3600
        }
        
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                user_config = json.load(f)
                default_config.update(user_config)
        
        return default_config
    
    async def handle_chat(self, request):
        """Handle chat requests"""
        
        try:
            data = await request.json()
            
            # Extract parameters
            domain = data.get('domain')
            query = data.get('query')
            session_id = data.get('session_id')
            stream = data.get('stream', False)
            include_sources = data.get('include_sources', True)
            
            # Validate required parameters
            if not domain:
                return web.json_response({
                    'error': 'Domain is required',
                    'code': 'MISSING_DOMAIN'
                }, status=400)
            
            if not query:
                return web.json_response({
                    'error': 'Query is required',
                    'code': 'MISSING_QUERY'
                }, status=400)
            
            # Get or create bot for domain
            bot = await self.bot_manager.get_or_create_bot(domain)
            
            # Handle streaming response
            if stream:
                response = web.StreamResponse()
                response.content_type = 'text/event-stream'
                response.headers['Cache-Control'] = 'no-cache'
                response.headers['Connection'] = 'keep-alive'
                await response.prepare(request)
                
                # Stream the response
                async for chunk in bot.chat(query, stream=True, include_sources=include_sources):
                    await response.write(f"data: {json.dumps({'chunk': chunk})}\n\n".encode())
                
                await response.write(b"data: [DONE]\n\n")
                return response
            
            else:
                # Non-streaming response
                chat_response = await bot.chat(
                    query=query,
                    stream=False,
                    include_sources=include_sources
                )
                
                return web.json_response({
                    'success': True,
                    'data': {
                        'answer': chat_response.answer,
                        'sources': chat_response.sources,
                        'query': chat_response.query,
                        'timestamp': chat_response.timestamp,
                        'processing_time': chat_response.processing_time,
                        'session_id': session_id
                    }
                })
                
        except Exception as e:
            print(f"Error in chat handler: {e}")
            return web.json_response({
                'error': str(e),
                'code': 'CHAT_ERROR'
            }, status=500)
    
    async def handle_initialize(self, request):
        """Initialize bot for a domain"""
        
        try:
            data = await request.json()
            domain = data.get('domain')
            force_reindex = data.get('force_reindex', False)
            
            if not domain:
                return web.json_response({
                    'error': 'Domain is required',
                    'code': 'MISSING_DOMAIN'
                }, status=400)
            
            # Create bot and initialize
            bot = TitoBot(domain)
            await bot.initialize(force_reindex=force_reindex)
            
            # Add to manager
            self.bot_manager.bots[domain] = bot
            
            return web.json_response({
                'success': True,
                'data': {
                    'domain': domain,
                    'status': 'initialized',
                    'stats': bot.get_stats()
                }
            })
            
        except Exception as e:
            print(f"Error in initialize handler: {e}")
            return web.json_response({
                'error': str(e),
                'code': 'INIT_ERROR'
            }, status=500)
    
    async def handle_status(self, request):
        """Get bot status for a domain"""
        
        domain = request.match_info.get('domain')
        
        if not domain:
            return web.json_response({
                'error': 'Domain is required',
                'code': 'MISSING_DOMAIN'
            }, status=400)
        
        if domain in self.bot_manager.bots:
            bot = self.bot_manager.bots[domain]
            return web.json_response({
                'success': True,
                'data': bot.get_stats()
            })
        else:
            return web.json_response({
                'success': False,
                'error': 'Bot not found for domain',
                'code': 'BOT_NOT_FOUND'
            }, status=404)
    
    async def handle_history(self, request):
        """Get conversation history"""
        
        domain = request.match_info.get('domain')
        
        if not domain:
            return web.json_response({
                'error': 'Domain is required',
                'code': 'MISSING_DOMAIN'
            }, status=400)
        
        if domain in self.bot_manager.bots:
            bot = self.bot_manager.bots[domain]
            return web.json_response({
                'success': True,
                'data': {
                    'history': bot.get_history(),
                    'domain': domain
                }
            })
        else:
            return web.json_response({
                'error': 'Bot not found for domain',
                'code': 'BOT_NOT_FOUND'
            }, status=404)
    
    async def handle_clear_history(self, request):
        """Clear conversation history"""
        
        try:
            data = await request.json()
            domain = data.get('domain')
            
            if not domain:
                return web.json_response({
                    'error': 'Domain is required',
                    'code': 'MISSING_DOMAIN'
                }, status=400)
            
            if domain in self.bot_manager.bots:
                bot = self.bot_manager.bots[domain]
                bot.clear_history()
                
                return web.json_response({
                    'success': True,
                    'message': 'History cleared'
                })
            else:
                return web.json_response({
                    'error': 'Bot not found for domain',
                    'code': 'BOT_NOT_FOUND'
                }, status=404)
                
        except Exception as e:
            return web.json_response({
                'error': str(e),
                'code': 'CLEAR_ERROR'
            }, status=500)
    
    async def handle_list_bots(self, request):
        """List all active bots"""
        
        bots = []
        for domain, bot in self.bot_manager.bots.items():
            stats = bot.get_stats()
            bots.append({
                'domain': domain,
                'is_initialized': stats['is_initialized'],
                'conversation_length': stats['conversation_length'],
                'indexed_at': stats.get('index_metadata', {}).get('indexed_at')
            })
        
        return web.json_response({
            'success': True,
            'data': {
                'bots': bots,
                'count': len(bots)
            }
        })
    
    async def handle_health(self, request):
        """Health check endpoint"""
        
        return web.json_response({
            'status': 'healthy',
            'timestamp': datetime.now().isoformat(),
            'active_bots': len(self.bot_manager.bots)
        })
    
    def create_app(self):
        """Create aiohttp application"""
        
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/chat', self.handle_chat)
        app.router.add_post('/api/initialize', self.handle_initialize)
        app.router.add_get('/api/status/{domain}', self.handle_status)
        app.router.add_get('/api/history/{domain}', self.handle_history)
        app.router.add_post('/api/clear-history', self.handle_clear_history)
        app.router.add_get('/api/bots', self.handle_list_bots)
        app.router.add_get('/api/health', self.handle_health)
        
        # Serve static files
        static_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            'frontend'
        )
        if os.path.exists(static_path):
            app.router.add_static('/', path=static_path, name='static')
        
        # Setup CORS
        cors = setup(app, defaults={
            "*": ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*"
            )
        })
        
        # Apply CORS to all routes
        for route in list(app.router.routes()):
            cors.add(route)
        
        return app
    
    def run(self):
        """Run the API server"""
        
        app = self.create_app()
        
        print(f"""
╔══════════════════════════════════════════╗
║           TitoBot API Server             ║
╠══════════════════════════════════════════╣
║  Status: Running                         ║
║  Host: {self.config['host']:34} ║
║  Port: {self.config['port']:<34} ║
╠══════════════════════════════════════════╣
║  Endpoints:                              ║
║  POST /api/chat          - Chat with bot ║
║  POST /api/initialize    - Init domain   ║
║  GET  /api/status/{domain} - Get status  ║
║  GET  /api/history/{domain} - Get history║
║  POST /api/clear-history - Clear history ║
║  GET  /api/bots         - List all bots  ║
║  GET  /api/health       - Health check   ║
╚══════════════════════════════════════════╝
        """)
        
        web.run_app(
            app,
            host=self.config['host'],
            port=self.config['port']
        )


def main():
    """Main entry point"""
    
    # Check for config file
    config_path = None
    if len(sys.argv) > 1:
        config_path = sys.argv[1]
    
    # Create and run server
    api = TitoBotAPI(config_path)
    api.run()


if __name__ == '__main__':
    main()