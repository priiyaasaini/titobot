"""
Simplified TitoBot - Works with minimal dependencies
This version uses only the packages you have installed
"""

import asyncio
import aiohttp
from aiohttp import web
from aiohttp_cors import setup, ResourceOptions
from bs4 import BeautifulSoup
import chromadb
from chromadb.config import Settings
import json
import hashlib
from typing import Dict, List, Optional
from datetime import datetime
from urllib.parse import urlparse, urljoin, urldefrag
import os
import google.generativeai as genai


class SimplifiedTitoBot:
    """Simplified version with basic functionality"""
    
    def __init__(self, domain: str):
        self.domain = domain
        self.base_url = f"https://{domain}" if not domain.startswith("http") else domain
        self.content_map = {}
        self.chunks = []
        
        # Sanitize domain for ChromaDB collection name
        # Remove protocol, replace special chars, ensure valid format
        import re
        clean_domain = domain.replace('https://', '').replace('http://', '')
        clean_domain = re.sub(r'[^a-zA-Z0-9._-]', '_', clean_domain)
        clean_domain = clean_domain.strip('_.-')
        
        # Ensure it starts and ends with alphanumeric
        if not clean_domain[0].isalnum():
            clean_domain = 'a' + clean_domain
        if not clean_domain[-1].isalnum():
            clean_domain = clean_domain + 'a'
            
        collection_name = f"titobot_{clean_domain}"[:63]  # ChromaDB has 63 char limit
        
        # Initialize ChromaDB
        self.chroma_client = chromadb.PersistentClient(
            path="./chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        self.collection = self.chroma_client.get_or_create_collection(
            name=collection_name
        )
        
        # Initialize Gemini with your API key
        genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")
        # Use gemini-1.5-flash which is available and free
        self.gemini_model = genai.GenerativeModel('gemini-1.5-flash')
        
        self.is_initialized = False
    
    async def crawl_website(self, max_pages: int = 50):
        """Simple web crawler"""
        visited = set()
        to_visit = [self.base_url]
        
        async with aiohttp.ClientSession() as session:
            while to_visit and len(visited) < max_pages:
                url = to_visit.pop(0)
                if url in visited:
                    continue
                
                visited.add(url)
                print(f"Crawling: {url}")
                
                try:
                    async with session.get(url, timeout=10) as response:
                        if response.status == 200:
                            html = await response.text()
                            
                            # Extract content
                            soup = BeautifulSoup(html, 'html.parser')
                            
                            # Remove unwanted elements
                            for element in soup(['script', 'style', 'nav', 'footer']):
                                element.decompose()
                            
                            # Get text content
                            text = soup.get_text(separator=' ', strip=True)
                            
                            # Store content
                            content_id = hashlib.md5(url.encode()).hexdigest()
                            self.content_map[content_id] = {
                                'url': url,
                                'title': soup.find('title').text if soup.find('title') else '',
                                'content': text[:5000],  # Limit content
                                'timestamp': datetime.now().isoformat()
                            }
                            
                            # Find links
                            for link in soup.find_all('a', href=True):
                                next_url = urljoin(url, link['href'])
                                if self._is_same_domain(next_url) and next_url not in visited:
                                    to_visit.append(next_url)
                            
                            await asyncio.sleep(0.5)  # Be polite
                            
                except Exception as e:
                    print(f"Error crawling {url}: {e}")
        
        print(f"Crawled {len(self.content_map)} pages")
    
    def _is_same_domain(self, url: str) -> bool:
        """Check if URL is from same domain"""
        try:
            parsed = urlparse(url)
            base_parsed = urlparse(self.base_url)
            return parsed.netloc == base_parsed.netloc
        except:
            return False
    
    def create_chunks(self):
        """Create simple chunks from content"""
        self.chunks = []
        
        for content_id, content_data in self.content_map.items():
            text = content_data['content']
            
            # Simple chunking by words
            words = text.split()
            chunk_size = 300
            
            for i in range(0, len(words), chunk_size - 50):  # 50 word overlap
                chunk_text = ' '.join(words[i:i + chunk_size])
                
                if len(chunk_text) > 50:  # Min chunk size
                    self.chunks.append({
                        'id': f"{content_id}_{i}",
                        'text': chunk_text,
                        'url': content_data['url'],
                        'title': content_data['title']
                    })
        
        print(f"Created {len(self.chunks)} chunks")
    
    def index_chunks(self):
        """Index chunks in ChromaDB"""
        if not self.chunks:
            return
        
        # Prepare data
        texts = [chunk['text'] for chunk in self.chunks]
        ids = [chunk['id'] for chunk in self.chunks]
        metadatas = [
            {'url': chunk['url'], 'title': chunk['title']}
            for chunk in self.chunks
        ]
        
        # Add to ChromaDB (it will handle embeddings)
        self.collection.add(
            documents=texts,
            ids=ids,
            metadatas=metadatas
        )
        
        print(f"Indexed {len(self.chunks)} chunks")
    
    async def initialize(self):
        """Initialize the bot"""
        print(f"Initializing bot for {self.domain}...")
        
        # Crawl website
        await self.crawl_website()
        
        # Create chunks
        self.create_chunks()
        
        # Index chunks
        self.index_chunks()
        
        self.is_initialized = True
        print("Bot initialized!")
    
    def search(self, query: str, k: int = 5) -> List[Dict]:
        """Search for relevant chunks"""
        if not self.is_initialized:
            return []
        
        # Search in ChromaDB
        results = self.collection.query(
            query_texts=[query],
            n_results=k
        )
        
        # Format results
        formatted_results = []
        if results['documents'] and len(results['documents'][0]) > 0:
            for i in range(len(results['documents'][0])):
                score = 1.0 - results['distances'][0][i] if results['distances'] else 0.5
                formatted_results.append({
                    'text': results['documents'][0][i],
                    'url': results['metadatas'][0][i]['url'],
                    'title': results['metadatas'][0][i]['title'],
                    'score': score,
                    'relevance_score': score  # Add this for frontend compatibility
                })
        
        return formatted_results
    
    def generate_response(self, query: str, contexts: List[Dict]) -> str:
        """Generate response using Gemini"""
        
        # Format contexts
        context_text = "\n\n".join([
            f"[Source: {ctx['title']}]\n{ctx['text']}"
            for ctx in contexts
        ])
        
        # Create prompt
        prompt = f"""You are a helpful assistant for {self.domain}. Answer the user's question based on the following context information.

Context from {self.domain}:
{context_text}

User Question: {query}

Instructions:
- Provide a helpful and accurate answer based on the context above
- Use structured formatting with bullet points, numbered lists, or tables when appropriate
- For lists of items or plans, use clear headings and subheadings
- Include key details like pricing, features, and specifications when available
- If the information is not in the context, say so
- Be concise but comprehensive
- Use markdown formatting for better readability

Answer:"""
        
        try:
            # Call Gemini
            response = self.gemini_model.generate_content(prompt)
            
            # Extract text from response
            if response and response.text:
                return response.text
            else:
                return "I couldn't generate a response. Please try again."
            
        except Exception as e:
            return f"Error generating response: {e}"
    
    async def chat(self, query: str) -> Dict:
        """Main chat function"""
        if not self.is_initialized:
            await self.initialize()
        
        # Search for relevant content
        search_results = self.search(query, k=5)
        
        # Generate response
        answer = self.generate_response(query, search_results)
        
        # Format sources for frontend (add number field)
        formatted_sources = []
        for i, source in enumerate(search_results, 1):
            formatted_sources.append({
                'number': i,
                'title': source['title'],
                'url': source['url'],
                'relevance_score': source.get('relevance_score', source.get('score', 0.5)),
                'snippet': source['text'][:200] + '...' if len(source['text']) > 200 else source['text']
            })
        
        return {
            'answer': answer,
            'sources': formatted_sources,
            'query': query,
            'timestamp': datetime.now().isoformat()
        }


# Simple API Server
class SimpleBotAPI:
    """Simple API server for the bot"""
    
    def __init__(self):
        self.bots = {}
    
    async def handle_chat(self, request):
        """Handle chat requests"""
        try:
            data = await request.json()
            domain = data.get('domain')
            query = data.get('query')
            
            if not domain or not query:
                return web.json_response({
                    'error': 'Domain and query are required'
                }, status=400)
            
            # Get or create bot
            if domain not in self.bots:
                self.bots[domain] = SimplifiedTitoBot(domain)
            
            bot = self.bots[domain]
            
            # Get response
            response = await bot.chat(query)
            
            return web.json_response({
                'success': True,
                'data': response
            })
            
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def handle_initialize(self, request):
        """Initialize bot for domain"""
        try:
            data = await request.json()
            domain = data.get('domain')
            
            if not domain:
                return web.json_response({
                    'error': 'Domain is required'
                }, status=400)
            
            # Create and initialize bot
            bot = SimplifiedTitoBot(domain)
            await bot.initialize()
            
            self.bots[domain] = bot
            
            # Return expected format with stats
            return web.json_response({
                'success': True,
                'data': {
                    'domain': domain,
                    'status': 'initialized',
                    'stats': {
                        'index_metadata': {
                            'num_chunks': len(bot.chunks),
                            'num_pages': len(bot.content_map)
                        }
                    }
                }
            })
            
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    def create_app(self):
        """Create web application"""
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/chat', self.handle_chat)
        app.router.add_post('/api/initialize', self.handle_initialize)
        
        # Serve frontend
        frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
        if os.path.exists(frontend_path):
            app.router.add_static('/', path=frontend_path, name='static')
        
        # Setup CORS
        cors = setup(app, defaults={
            "*": ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*"
            )
        })
        
        for route in list(app.router.routes()):
            cors.add(route)
        
        return app
    
    def run(self):
        """Run the server"""
        app = self.create_app()
        
        print("""
============================================
     Simplified TitoBot Server            
============================================
  Status: Running                         
  URL: http://localhost:8080              
  Frontend: http://localhost:8080/index.html
============================================
        """)
        
        web.run_app(app, host='0.0.0.0', port=8080)


if __name__ == '__main__':
    # Run the simplified server
    api = SimpleBotAPI()
    api.run()