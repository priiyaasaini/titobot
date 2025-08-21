"""
TitoBot Main Application
Orchestrates web scraping, content storage, and conversational AI
"""

import asyncio
import logging
import yaml
from typing import Dict, Optional
from pathlib import Path
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from titobot.web_scraper import WebScraper, scrape_website
from titobot.chromadb_manager import ChromaDBManager
try:
    from titobot.claude_chatbot import ClaudeChatbot
except ImportError:
    ClaudeChatbot = None
from titobot.openai_chatbot import OpenAIChatbot

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class TitoBot:
    """Main TitoBot application class"""
    
    def __init__(self, config_path: str = "titobot_config.yaml"):
        """Initialize TitoBot with configuration"""
        self.config = self.load_config(config_path)
        self.chromadb_manager = ChromaDBManager(self.config)
        
        # Try Claude first, fall back to OpenAI/Mock
        if 'claude' in self.config and ClaudeChatbot:
            try:
                self.chatbot = ClaudeChatbot(self.config, self.chromadb_manager)
                logger.info("Using Claude chatbot")
            except Exception as e:
                logger.warning(f"Failed to initialize Claude: {e}")
                self.chatbot = OpenAIChatbot(self.config, self.chromadb_manager)
                logger.info("Falling back to OpenAI/Mock chatbot")
        else:
            self.chatbot = OpenAIChatbot(self.config, self.chromadb_manager)
            logger.info("Using OpenAI/Mock chatbot")
        
        self.current_domain = None
        
    def load_config(self, config_path: str) -> Dict:
        """Load configuration from YAML file"""
        config_file = Path(config_path)
        if not config_file.exists():
            # Try to find config in parent directories
            for parent in config_file.parents:
                potential_config = parent / config_path
                if potential_config.exists():
                    config_file = potential_config
                    break
        
        if not config_file.exists():
            raise FileNotFoundError(f"Configuration file not found: {config_path}")
        
        with open(config_file, 'r') as f:
            config = yaml.safe_load(f)
        
        logger.info(f"Loaded configuration from {config_file}")
        return config
    
    async def index_website(self, url: str) -> Dict:
        """Index a website for conversational access"""
        logger.info(f"Starting website indexing for: {url}")
        
        # Extract domain for reference
        from urllib.parse import urlparse
        parsed = urlparse(url)
        self.current_domain = parsed.netloc
        
        try:
            # Step 1: Scrape website content
            logger.info("Step 1: Scraping website content...")
            scraped_content = await scrape_website(url, self.config)
            logger.info(f"Scraped {len(scraped_content)} pages")
            
            # Step 2: Store in ChromaDB
            logger.info("Step 2: Storing content in ChromaDB...")
            chunks_stored = self.chromadb_manager.store_website_content(
                scraped_content, 
                self.current_domain
            )
            logger.info(f"Stored {chunks_stored} content chunks")
            
            # Get collection info
            collection_info = self.chromadb_manager.get_collection_info()
            
            return {
                'status': 'success',
                'domain': self.current_domain,
                'pages_scraped': len(scraped_content),
                'chunks_stored': chunks_stored,
                'collection_info': collection_info
            }
            
        except Exception as e:
            logger.error(f"Error indexing website: {str(e)}")
            return {
                'status': 'error',
                'error': str(e)
            }
    
    def chat(self, query: str, conversation_id: Optional[str] = None) -> Dict:
        """Process a chat query"""
        # Check if we have indexed content
        collection_info = self.chromadb_manager.get_collection_info()
        if collection_info.get('total_documents', 0) == 0:
            return {
                'error': 'No website indexed. Please index a website first.',
                'response': 'Please provide a website URL to index first.'
            }
        
        # Use domain from metadata if not set
        domain = self.current_domain or collection_info.get('metadata', {}).get('domain', 'the website')
        
        return self.chatbot.generate_response(
            query,
            conversation_id,
            domain
        )
    
    def stream_chat(self, query: str, conversation_id: Optional[str] = None):
        """Stream chat response"""
        if not self.current_domain:
            yield {
                'type': 'error',
                'error': 'No website indexed. Please index a website first.'
            }
            return
        
        for chunk in self.chatbot.stream_response(
            query,
            conversation_id,
            self.current_domain
        ):
            yield chunk
    
    def search(self, query: str, n_results: int = 5) -> Dict:
        """Search indexed content"""
        return self.chromadb_manager.search(query, n_results)
    
    def get_status(self) -> Dict:
        """Get current status of TitoBot"""
        collection_info = self.chromadb_manager.get_collection_info()
        
        # Check if domain is in metadata
        if not self.current_domain and collection_info.get('metadata', {}).get('domain'):
            self.current_domain = collection_info['metadata']['domain']
        
        # Determine which model is being used
        if hasattr(self.chatbot, 'model'):
            model = self.chatbot.model
        else:
            model = self.config.get('openai', {}).get('model', 'mock')
        
        return {
            'current_domain': self.current_domain or collection_info.get('metadata', {}).get('domain'),
            'collection_info': collection_info,
            'chatbot_model': model,
            'ready': collection_info.get('total_documents', 0) > 0
        }
    
    def clear_index(self):
        """Clear the current index"""
        self.chromadb_manager.clear_collection()
        self.current_domain = None
        logger.info("Cleared index and reset domain")


async def main():
    """Main entry point for CLI usage"""
    import argparse
    
    parser = argparse.ArgumentParser(description='TitoBot - Transform websites into conversational platforms')
    parser.add_argument('command', choices=['index', 'chat', 'search', 'status', 'clear'],
                       help='Command to execute')
    parser.add_argument('--url', help='Website URL to index')
    parser.add_argument('--query', help='Query for chat or search')
    parser.add_argument('--config', default='titobot_config.yaml', help='Path to config file')
    parser.add_argument('--conversation-id', help='Conversation ID for chat continuity')
    
    args = parser.parse_args()
    
    # Initialize TitoBot
    bot = TitoBot(args.config)
    
    if args.command == 'index':
        if not args.url:
            print("Error: --url required for index command")
            return
        
        print(f"Indexing website: {args.url}")
        result = await bot.index_website(args.url)
        print(f"Result: {result}")
        
    elif args.command == 'chat':
        if not args.query:
            print("Error: --query required for chat command")
            return
        
        response = bot.chat(args.query, args.conversation_id)
        print(f"\nResponse:\n{response.get('response', 'No response')}")
        
        if response.get('sources'):
            print(f"\nSources: {', '.join(response['sources'])}")
    
    elif args.command == 'search':
        if not args.query:
            print("Error: --query required for search command")
            return
        
        results = bot.search(args.query)
        print(f"\nSearch Results ({results.get('total_results', 0)} found):")
        
        for i, result in enumerate(results.get('results', []), 1):
            print(f"\n{i}. {result.get('metadata', {}).get('title', 'Untitled')}")
            print(f"   URL: {result.get('metadata', {}).get('url', 'N/A')}")
            print(f"   Content: {result.get('content', '')[:200]}...")
    
    elif args.command == 'status':
        status = bot.get_status()
        print("\nTitoBot Status:")
        print(f"  Current Domain: {status.get('current_domain', 'None')}")
        print(f"  Ready: {status.get('ready', False)}")
        print(f"  Model: {status.get('chatbot_model', 'N/A')}")
        print(f"  Documents: {status.get('collection_info', {}).get('total_documents', 0)}")
    
    elif args.command == 'clear':
        bot.clear_index()
        print("Index cleared successfully")


if __name__ == "__main__":
    asyncio.run(main())