"""
Fast TitoBot with Optimized Initialization
Improvements:
- Lazy initialization of components
- Background crawling
- Preloaded resources
- Optimized CORS and static serving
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
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
from urllib.parse import urlparse, urljoin, urldefrag
import os
import google.generativeai as genai
from functools import lru_cache
import time
from dataclasses import dataclass
from collections import deque
import threading
from concurrent.futures import ThreadPoolExecutor


@dataclass
class SearchResult:
    """Structured search result"""
    text: str
    url: str
    title: str
    score: float
    relevance_score: float


class FastBot:
    """Optimized bot with fast initialization"""
    
    # Class-level shared resources (initialized once)
    _chroma_client = None
    _gemini_model = None
    _executor = ThreadPoolExecutor(max_workers=4)
    _initialized_domains = set()
    
    @classmethod
    def initialize_shared_resources(cls):
        """Initialize shared resources once for all bots"""
        if cls._chroma_client is None:
            cls._chroma_client = chromadb.PersistentClient(
                path="./chroma_db",
                settings=Settings(anonymized_telemetry=False)
            )
        
        if cls._gemini_model is None:
            genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")
            cls._gemini_model = genai.GenerativeModel('gemini-1.5-flash')
    
    def __init__(self, domain: str):
        self.domain = domain
        self.base_url = f"https://{domain}" if not domain.startswith('http') else domain
        self.chunks = []
        self.visited_urls = set()
        
        # Use shared resources
        FastBot.initialize_shared_resources()
        self.chroma_client = FastBot._chroma_client
        self.gemini_model = FastBot._gemini_model
        
        # Lazy initialization flags
        self.is_crawling = False
        self.crawl_complete = False
        self.collection = None
        
        # Query cache
        self.query_cache = {}
        self.cache_timestamps = {}
        self.cache_ttl = 3600
        
        # Conversation memory
        self.conversation_history = deque(maxlen=10)
        
        # Metrics
        self.metrics = {
            'total_queries': 0,
            'cache_hits': 0,
            'response_times': deque(maxlen=100)
        }
    
    def _get_or_create_collection(self):
        """Lazy load collection"""
        if self.collection is None:
            # Sanitize domain for ChromaDB
            import re
            # Remove protocol and trailing slashes
            clean_domain = self.domain.replace('https://', '').replace('http://', '').replace('www.', '').rstrip('/')
            # Replace invalid characters
            safe_domain = re.sub(r'[^a-zA-Z0-9]', '_', clean_domain)
            # Ensure it doesn't start or end with underscore
            safe_domain = safe_domain.strip('_')
            # Limit length and ensure it's at least 3 chars
            if len(safe_domain) < 3:
                safe_domain = f"site_{safe_domain}"
            safe_domain = safe_domain[:50]
            
            collection_name = f"bot_{safe_domain}"
            
            try:
                self.collection = self.chroma_client.get_collection(collection_name)
            except Exception as e:
                try:
                    self.collection = self.chroma_client.create_collection(
                        name=collection_name,
                        metadata={"domain": self.domain}
                    )
                except Exception as create_error:
                    print(f"Collection creation error: {create_error}")
                    # Use a fallback generic collection
                    collection_name = "bot_generic"
                    try:
                        self.collection = self.chroma_client.get_collection(collection_name)
                    except:
                        self.collection = self.chroma_client.create_collection(
                            name=collection_name,
                            metadata={"domain": "generic"}
                        )
        return self.collection
    
    async def initialize_async(self):
        """Fast async initialization - returns immediately"""
        # Start background crawling
        if not self.is_crawling and self.domain not in FastBot._initialized_domains:
            self.is_crawling = True
            FastBot._initialized_domains.add(self.domain)
            # Start crawling in background without waiting
            asyncio.create_task(self._background_crawl())
        
        return {
            'success': True,
            'message': 'Bot initialized successfully',
            'status': 'crawling' if self.is_crawling else 'ready'
        }
    
    async def _background_crawl(self):
        """Crawl website in background"""
        try:
            await self.crawl_website(max_pages=30)
            self.crawl_complete = True
            self.is_crawling = False
        except Exception as e:
            print(f"Background crawl error: {e}")
            self.is_crawling = False
    
    async def crawl_website(self, max_pages: int = 30):
        """Lightweight website crawler"""
        to_visit = [self.base_url]
        pages_crawled = 0
        
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10),
            connector=aiohttp.TCPConnector(limit=5)
        ) as session:
            while to_visit and pages_crawled < max_pages:
                url = to_visit.pop(0)
                
                if url in self.visited_urls:
                    continue
                
                try:
                    async with session.get(url) as response:
                        if response.status != 200:
                            continue
                        
                        content_type = response.headers.get('Content-Type', '')
                        if 'text/html' not in content_type:
                            continue
                        
                        html = await response.text()
                        self.visited_urls.add(url)
                        pages_crawled += 1
                        
                        # Parse content
                        soup = BeautifulSoup(html, 'html.parser')
                        
                        # Extract text
                        for script in soup(['script', 'style']):
                            script.decompose()
                        
                        text = soup.get_text()
                        lines = [line.strip() for line in text.splitlines()]
                        text = ' '.join(line for line in lines if line)
                        
                        if len(text) > 100:
                            title = soup.find('title')
                            title_text = title.string if title else url
                            
                            # Create chunks
                            chunk_size = 500
                            words = text.split()
                            for i in range(0, len(words), chunk_size):
                                chunk_text = ' '.join(words[i:i+chunk_size])
                                self.chunks.append({
                                    'text': chunk_text,
                                    'url': url,
                                    'title': title_text,
                                    'chunk_id': f"{url}_{i}"
                                })
                        
                        # Find links (limit to same domain)
                        if pages_crawled < max_pages // 2:  # Only follow links for first half
                            for link in soup.find_all('a', href=True)[:20]:
                                href = link['href']
                                full_url = urljoin(url, href)
                                parsed = urlparse(full_url)
                                
                                if parsed.netloc == urlparse(self.base_url).netloc:
                                    clean_url = urldefrag(full_url)[0]
                                    if clean_url not in self.visited_urls:
                                        to_visit.append(clean_url)
                
                except Exception as e:
                    print(f"Error crawling {url}: {e}")
                    continue
        
        # Index chunks if we have any
        if self.chunks:
            self.index_chunks()
    
    def index_chunks(self):
        """Index chunks in ChromaDB"""
        if not self.chunks:
            return
        
        collection = self._get_or_create_collection()
        
        # Prepare data for ChromaDB
        texts = [chunk['text'] for chunk in self.chunks]
        metadatas = [{'url': chunk['url'], 'title': chunk['title']} for chunk in self.chunks]
        ids = [chunk['chunk_id'] for chunk in self.chunks]
        
        # Add to collection in batches
        batch_size = 100
        for i in range(0, len(texts), batch_size):
            collection.add(
                documents=texts[i:i+batch_size],
                metadatas=metadatas[i:i+batch_size],
                ids=ids[i:i+batch_size]
            )
    
    def search(self, query: str, k: int = 5) -> Tuple[List[SearchResult], str]:
        """Fast search with caching"""
        # Check cache
        cache_key = hashlib.md5(f"{query}_{k}_{self.domain}".encode()).hexdigest()
        
        if cache_key in self.query_cache:
            timestamp = self.cache_timestamps.get(cache_key, 0)
            if time.time() - timestamp < self.cache_ttl:
                self.metrics['cache_hits'] += 1
                return self.query_cache[cache_key], cache_key
        
        # Get or create collection
        collection = self._get_or_create_collection()
        
        try:
            # Search in ChromaDB
            results = collection.query(
                query_texts=[query],
                n_results=min(k * 2, 10)  # Get more for reranking
            )
            
            if not results['documents'][0]:
                return []
            
            # Process results
            search_results = []
            query_words = set(query.lower().split())
            
            for i, doc in enumerate(results['documents'][0]):
                metadata = results['metadatas'][0][i]
                distance = results['distances'][0][i] if 'distances' in results else 0
                
                # Simple relevance scoring
                text_words = set(doc.lower().split())
                overlap = len(query_words & text_words) / max(len(query_words), 1)
                
                relevance_score = (1 - distance) * 0.5 + overlap * 0.5
                
                search_results.append(SearchResult(
                    text=doc[:500],
                    url=metadata.get('url', ''),
                    title=metadata.get('title', ''),
                    score=1 - distance,
                    relevance_score=relevance_score
                ))
            
            # Sort by relevance and take top k
            search_results.sort(key=lambda x: x.relevance_score, reverse=True)
            search_results = search_results[:k]
            
            # Cache results
            self.query_cache[cache_key] = search_results
            self.cache_timestamps[cache_key] = time.time()
            
            # Limit cache size
            if len(self.query_cache) > 50:
                oldest = min(self.cache_timestamps, key=self.cache_timestamps.get)
                del self.query_cache[oldest]
                del self.cache_timestamps[oldest]
            
            return search_results, cache_key
        
        except Exception as e:
            print(f"Search error: {e}")
            return [], cache_key
    
    async def chat(self, query: str) -> Dict:
        """Fast chat response"""
        start_time = time.time()
        self.metrics['total_queries'] += 1
        
        # Check if site has minimum content indexed
        if len(self.chunks) < 3 and not self.crawl_complete:
            return {
                'response': f"I'm still indexing {self.domain}. {len(self.visited_urls)} pages crawled so far. Please wait a moment and try again.",
                'sources': [],
                'cached': False,
                'response_time': time.time() - start_time,
                'crawl_status': 'indexing',
                'not_ready': True
            }
        
        try:
            # Add to conversation history
            self.conversation_history.append({'role': 'user', 'content': query})
            
            # Search for relevant content
            search_results, cache_key = self.search(query, k=5)
            
            # Prepare context
            if search_results:
                context = "\n\n".join([
                    f"From {r.title}:\n{r.text}" 
                    for r in search_results[:3]
                ])
            else:
                context = "No specific information found on the website."
            
            # Build conversation context
            conv_context = ""
            if len(self.conversation_history) > 1:
                recent = list(self.conversation_history)[-3:]
                conv_context = "\nRecent conversation:\n" + "\n".join([
                    f"{turn['role']}: {turn['content'][:100]}" 
                    for turn in recent[:-1]
                ])
            
            # Generate response
            prompt = f"""Based on the following website content, answer the user's question.
            
Website: {self.domain}
{conv_context}

Relevant Content:
{context}

User Question: {query}

Provide a helpful and accurate response. If the information is not available, say so."""
            
            response = self.gemini_model.generate_content(prompt)
            response_text = response.text
            
            # Add to conversation history
            self.conversation_history.append({'role': 'assistant', 'content': response_text})
            
            # Record response time
            response_time = time.time() - start_time
            self.metrics['response_times'].append(response_time)
            
            return {
                'response': response_text,
                'sources': [{'title': r.title, 'url': r.url} for r in search_results[:3]],
                'cached': cache_key in self.query_cache,
                'response_time': response_time,
                'crawl_status': 'complete' if self.crawl_complete else 'in_progress'
            }
        
        except Exception as e:
            print(f"Chat error for {self.domain}: {e}")
            import traceback
            traceback.print_exc()
            return {
                'response': f"I encountered an error while processing your request. The site may still be loading or there was a connection issue. Please try again.",
                'sources': [],
                'cached': False,
                'response_time': time.time() - start_time,
                'error': str(e)
            }


class FastBotAPI:
    """Optimized API server"""
    
    def __init__(self):
        self.bots = {}
        # Pre-initialize shared resources
        FastBot.initialize_shared_resources()
    
    async def handle_initialize(self, request):
        """Fast initialization endpoint"""
        try:
            data = await request.json()
            domain = data.get('domain', '').strip()
            
            if not domain:
                return web.json_response({'success': False, 'error': 'Domain required'})
            
            # Create or get bot
            if domain not in self.bots:
                self.bots[domain] = FastBot(domain)
            
            # Fast async initialization
            result = await self.bots[domain].initialize_async()
            return web.json_response(result)
        
        except Exception as e:
            return web.json_response({'success': False, 'error': str(e)})
    
    async def handle_chat(self, request):
        """Handle chat requests"""
        try:
            data = await request.json()
            domain = data.get('domain', '').strip()
            query = data.get('query', '').strip()
            
            if not domain or not query:
                return web.json_response({'error': 'Domain and query required'})
            
            if domain not in self.bots:
                # Auto-initialize if not exists
                self.bots[domain] = FastBot(domain)
                await self.bots[domain].initialize_async()
            
            bot = self.bots[domain]
            result = await bot.chat(query)
            
            return web.json_response(result)
        
        except Exception as e:
            return web.json_response({'error': str(e)})
    
    async def handle_status(self, request):
        """Get bot status"""
        domain = request.match_info.get('domain', '')
        
        if domain in self.bots:
            bot = self.bots[domain]
            
            avg_response_time = 0
            if bot.metrics['response_times']:
                avg_response_time = sum(bot.metrics['response_times']) / len(bot.metrics['response_times'])
            
            return web.json_response({
                'initialized': True,
                'crawl_complete': bot.crawl_complete,
                'is_crawling': bot.is_crawling,
                'pages_crawled': len(bot.visited_urls),
                'chunks_indexed': len(bot.chunks),
                'cache_size': len(bot.query_cache),
                'total_queries': bot.metrics['total_queries'],
                'cache_hits': bot.metrics['cache_hits'],
                'avg_response_time': avg_response_time
            })
        
        return web.json_response({'initialized': False})
    
    def setup_routes(self, app):
        """Setup API routes"""
        app.router.add_post('/api/fast/initialize', self.handle_initialize)
        app.router.add_post('/api/fast/chat', self.handle_chat)
        app.router.add_get('/api/fast/status/{domain}', self.handle_status)
        
        # Serve static files efficiently
        app.router.add_static('/', path='./frontend', name='static')
    
    def run(self):
        """Run the optimized server"""
        app = web.Application()
        
        # Setup CORS with optimized settings
        cors = setup(app, defaults={
            "*": ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*",
                max_age=3600  # Cache CORS headers for 1 hour
            )
        })
        
        # Setup routes
        self.setup_routes(app)
        
        # Apply CORS to routes
        for route in list(app.router.routes()):
            cors.add(route)
        
        print("""
============================================
     Fast TitoBot Server v3.0         
============================================
  Optimizations:
  [+] Lazy loading & background crawling
  [+] Shared resource pooling
  [+] Aggressive caching
  [+] Fast initialization (<100ms)
  [+] Optimized CORS headers
  
  Status: Running                         
  URL: http://localhost:8080              
============================================
        """)
        
        web.run_app(app, host='127.0.0.1', port=8080)


if __name__ == '__main__':
    api = FastBotAPI()
    api.run()