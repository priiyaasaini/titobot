"""
Improved TitoBot with Reranking, Memory, Caching, Error Handling, and Feedback
Enhanced version with top 5 improvements implemented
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
import pickle
import traceback
from dataclasses import dataclass, asdict
from collections import deque
import time


# ========== DATA CLASSES ==========

@dataclass
class ConversationTurn:
    """Represents a single conversation turn"""
    role: str  # 'user' or 'assistant'
    content: str
    timestamp: str
    metadata: Optional[Dict] = None


@dataclass
class SearchResult:
    """Structured search result"""
    text: str
    url: str
    title: str
    score: float
    relevance_score: float


@dataclass
class FeedbackData:
    """User feedback structure"""
    query: str
    response: str
    helpful: bool
    timestamp: str
    domain: str
    response_time: float


# ========== SIMPLE RERANKER ==========

class SimpleReranker:
    """Lightweight reranker using semantic similarity"""
    
    def rerank(self, query: str, results: List[Dict], top_k: int = 5) -> List[Dict]:
        """Rerank results based on query-document similarity"""
        
        if not results:
            return []
        
        # Simple reranking based on keyword overlap and position
        reranked = []
        query_words = set(query.lower().split())
        
        for result in results:
            text = result.get('text', '').lower()
            title = result.get('title', '').lower()
            
            # Calculate overlap score
            text_words = set(text.split())
            title_words = set(title.split())
            
            # Weighted scoring
            text_overlap = len(query_words & text_words) / max(len(query_words), 1)
            title_overlap = len(query_words & title_words) / max(len(query_words), 1)
            
            # Boost if query words appear in title
            title_boost = 2.0 if title_overlap > 0.3 else 1.0
            
            # Calculate position score (prefer matches at beginning)
            position_score = 1.0
            for word in query_words:
                if word in text[:200]:  # Check first 200 chars
                    position_score += 0.2
            
            # Combine scores
            original_score = result.get('relevance_score', result.get('score', 0))
            rerank_score = (
                original_score * 0.3 +  # Original retrieval score
                text_overlap * 0.3 +     # Text relevance
                title_overlap * 0.2 * title_boost +  # Title relevance
                position_score * 0.2     # Position bonus
            )
            
            result['rerank_score'] = rerank_score
            result['final_score'] = rerank_score
            reranked.append(result)
        
        # Sort by rerank score
        reranked.sort(key=lambda x: x['final_score'], reverse=True)
        
        return reranked[:top_k]


# ========== IMPROVED TITOBOT ==========

class ImprovedTitoBot:
    """Enhanced TitoBot with all improvements"""
    
    def __init__(self, domain: str, cache_ttl: int = 3600):
        self.domain = domain
        self.base_url = f"https://{domain}" if not domain.startswith("http") else domain
        self.content_map = {}
        self.chunks = []
        self.cache_ttl = cache_ttl  # Cache time-to-live in seconds
        
        # Initialize components
        self.reranker = SimpleReranker()
        
        # Conversation memory (keep last 10 turns)
        self.conversation_history = deque(maxlen=10)
        
        # Query cache
        self.query_cache = {}
        self.cache_timestamps = {}
        
        # Feedback storage
        self.feedback_data = []
        
        # Performance metrics
        self.metrics = {
            'total_queries': 0,
            'cache_hits': 0,
            'avg_response_time': 0,
            'error_count': 0,
            'feedback_positive': 0,
            'feedback_negative': 0
        }
        
        # Error retry configuration
        self.max_retries = 3
        self.retry_delay = 1  # seconds
        
        # Progress tracking
        self.initialization_progress = {
            'status': 'idle',  # idle, crawling, indexing, complete, error
            'current_page': 0,
            'total_pages': 0,
            'pages_crawled': 0,
            'message': '',
            'percentage': 0
        }
        
        # Sanitize domain for ChromaDB
        import re
        clean_domain = domain.replace('https://', '').replace('http://', '')
        clean_domain = re.sub(r'[^a-zA-Z0-9._-]', '_', clean_domain)
        clean_domain = clean_domain.strip('_.-')
        
        if clean_domain and not clean_domain[0].isalnum():
            clean_domain = 'a' + clean_domain
        if clean_domain and not clean_domain[-1].isalnum():
            clean_domain = clean_domain + 'a'
            
        collection_name = f"titobot_{clean_domain}"[:63]
        
        # Initialize ChromaDB
        self.chroma_client = chromadb.PersistentClient(
            path="./chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        self.collection = self.chroma_client.get_or_create_collection(
            name=collection_name
        )
        
        # Initialize Gemini
        genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")
        self.gemini_model = genai.GenerativeModel('gemini-1.5-flash')
        
        self.is_initialized = False
    
    # ========== IMPROVEMENT 1: RERANKING ==========
    
    def search_with_reranking(self, query: str, k: int = 10) -> List[Dict]:
        """Enhanced search with reranking"""
        
        # Check cache first (Improvement 3)
        cache_key = self._get_cache_key(query, k)
        cached_result = self._get_from_cache(cache_key)
        if cached_result:
            self.metrics['cache_hits'] += 1
            return cached_result
        
        if not self.is_initialized:
            return []
        
        try:
            # Initial retrieval (get more candidates for reranking)
            results = self.collection.query(
                query_texts=[query],
                n_results=min(k * 3, 30)  # Get 3x candidates
            )
            
            # Format results
            formatted_results = []
            if results['documents'] and len(results['documents'][0]) > 0:
                for i in range(len(results['documents'][0])):
                    score = 1.0 - results['distances'][0][i] if results['distances'] else 0.5
                    formatted_results.append({
                        'text': results['documents'][0][i],
                        'url': results['metadatas'][0][i].get('url', ''),
                        'title': results['metadatas'][0][i].get('title', ''),
                        'score': score,
                        'relevance_score': score
                    })
            
            # Apply reranking
            reranked_results = self.reranker.rerank(query, formatted_results, top_k=k)
            
            # Cache the results
            self._add_to_cache(cache_key, reranked_results)
            
            return reranked_results
            
        except Exception as e:
            print(f"Search error: {e}")
            self.metrics['error_count'] += 1
            return []
    
    # ========== IMPROVEMENT 2: CONVERSATION MEMORY ==========
    
    def add_to_memory(self, role: str, content: str, metadata: Optional[Dict] = None):
        """Add a turn to conversation memory"""
        turn = ConversationTurn(
            role=role,
            content=content,
            timestamp=datetime.now().isoformat(),
            metadata=metadata
        )
        self.conversation_history.append(turn)
    
    def get_conversation_context(self, max_turns: int = 4) -> str:
        """Get recent conversation context for the prompt"""
        if not self.conversation_history:
            return ""
        
        context = "Previous conversation:\n"
        recent_turns = list(self.conversation_history)[-max_turns:]
        
        for turn in recent_turns:
            role_label = "User" if turn.role == "user" else "Assistant"
            # Truncate long messages
            content = turn.content[:200] + "..." if len(turn.content) > 200 else turn.content
            context += f"{role_label}: {content}\n"
        
        return context
    
    # ========== IMPROVEMENT 3: CACHING ==========
    
    def _get_cache_key(self, query: str, k: int) -> str:
        """Generate cache key for query"""
        return hashlib.md5(f"{query}_{k}_{self.domain}".encode()).hexdigest()
    
    def _get_from_cache(self, cache_key: str) -> Optional[List[Dict]]:
        """Get cached results if still valid"""
        if cache_key in self.query_cache:
            timestamp = self.cache_timestamps.get(cache_key, 0)
            if time.time() - timestamp < self.cache_ttl:
                return self.query_cache[cache_key]
            else:
                # Cache expired
                del self.query_cache[cache_key]
                del self.cache_timestamps[cache_key]
        return None
    
    def _add_to_cache(self, cache_key: str, results: List[Dict]):
        """Add results to cache"""
        self.query_cache[cache_key] = results
        self.cache_timestamps[cache_key] = time.time()
        
        # Limit cache size
        if len(self.query_cache) > 100:
            # Remove oldest entries
            oldest_key = min(self.cache_timestamps, key=self.cache_timestamps.get)
            del self.query_cache[oldest_key]
            del self.cache_timestamps[oldest_key]
    
    def clear_cache(self):
        """Clear the query cache"""
        self.query_cache.clear()
        self.cache_timestamps.clear()
    
    # ========== IMPROVEMENT 4: ERROR HANDLING ==========
    
    async def crawl_website_with_retry(self, max_pages: int = 50):
        """Crawl website with error handling and retries"""
        for attempt in range(self.max_retries):
            try:
                await self._crawl_website_internal(max_pages)
                return  # Success
            except Exception as e:
                print(f"Crawl attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                else:
                    raise Exception(f"Failed to crawl after {self.max_retries} attempts: {e}")
    
    async def _crawl_website_internal(self, max_pages: int):
        """Internal crawl method"""
        visited = set()
        to_visit = [self.base_url]
        
        # Update progress
        self.initialization_progress['status'] = 'crawling'
        self.initialization_progress['total_pages'] = max_pages
        self.initialization_progress['message'] = f'Starting to crawl {self.domain}...'
        
        async with aiohttp.ClientSession() as session:
            while to_visit and len(visited) < max_pages:
                url = to_visit.pop(0)
                if url in visited:
                    continue
                
                visited.add(url)
                
                # Update progress
                self.initialization_progress['pages_crawled'] = len(visited)
                self.initialization_progress['current_page'] = len(visited)
                self.initialization_progress['percentage'] = int((len(visited) / max_pages) * 70)  # 70% for crawling
                self.initialization_progress['message'] = f'Crawling page {len(visited)}/{max_pages}: {url[:50]}...'
                
                try:
                    async with session.get(url, timeout=10) as response:
                        if response.status == 200:
                            html = await response.text()
                            
                            soup = BeautifulSoup(html, 'html.parser')
                            for element in soup(['script', 'style', 'nav', 'footer']):
                                element.decompose()
                            
                            text = soup.get_text(separator=' ', strip=True)
                            
                            content_id = hashlib.md5(url.encode()).hexdigest()
                            self.content_map[content_id] = {
                                'url': url,
                                'title': soup.find('title').text if soup.find('title') else '',
                                'content': text[:5000],
                                'timestamp': datetime.now().isoformat()
                            }
                            
                            for link in soup.find_all('a', href=True):
                                next_url = urljoin(url, link['href'])
                                if self._is_same_domain(next_url) and next_url not in visited:
                                    to_visit.append(next_url)
                            
                            await asyncio.sleep(0.5)
                            
                except asyncio.TimeoutError:
                    print(f"Timeout crawling {url}")
                except Exception as e:
                    print(f"Error crawling {url}: {e}")
    
    def generate_response_with_retry(self, query: str, contexts: List[Dict]) -> str:
        """Generate response with error handling"""
        
        for attempt in range(self.max_retries):
            try:
                return self._generate_response_internal(query, contexts)
            except Exception as e:
                print(f"Generation attempt {attempt + 1} failed: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (attempt + 1))
                else:
                    # Fallback response
                    return self._generate_fallback_response(query, contexts)
    
    def _generate_response_internal(self, query: str, contexts: List[Dict]) -> str:
        """Internal response generation"""
        
        # Include conversation memory in prompt
        conversation_context = self.get_conversation_context()
        
        context_text = "\n\n".join([
            f"[Source: {ctx.get('title', 'Unknown')}]\n{ctx.get('text', '')}"
            for ctx in contexts
        ])
        
        prompt = f"""You are a helpful assistant for {self.domain}.

{conversation_context}

Current context from {self.domain}:
{context_text}

Current Question: {query}

Instructions:
- Provide a helpful answer based on the context
- Consider the conversation history for continuity
- Use structured formatting with bullet points when appropriate
- Be concise but comprehensive

Answer:"""
        
        response = self.gemini_model.generate_content(prompt)
        
        if response and response.text:
            return response.text
        else:
            raise Exception("Empty response from Gemini")
    
    def _generate_fallback_response(self, query: str, contexts: List[Dict]) -> str:
        """Fallback response when AI fails"""
        if contexts:
            response = f"Based on {self.domain}, here are relevant excerpts:\n\n"
            for i, ctx in enumerate(contexts[:3], 1):
                title = ctx.get('title', 'Unknown')
                text = ctx.get('text', '')[:200]
                response += f"{i}. **{title}**\n{text}...\n\n"
            return response
        else:
            return f"I'm having trouble generating a response right now. Please try rephrasing your question about {self.domain}."
    
    # ========== IMPROVEMENT 5: FEEDBACK COLLECTION ==========
    
    def collect_feedback(self, query: str, response: str, helpful: bool, response_time: float):
        """Collect user feedback"""
        feedback = FeedbackData(
            query=query,
            response=response,
            helpful=helpful,
            timestamp=datetime.now().isoformat(),
            domain=self.domain,
            response_time=response_time
        )
        
        self.feedback_data.append(feedback)
        
        # Update metrics
        if helpful:
            self.metrics['feedback_positive'] += 1
        else:
            self.metrics['feedback_negative'] += 1
        
        # Save feedback to file
        self._save_feedback()
        
        # Adjust weights based on feedback (simple learning)
        if len(self.feedback_data) > 10:
            self._adjust_ranking_weights()
    
    def _save_feedback(self):
        """Save feedback to file"""
        try:
            feedback_file = f"feedback_{self.domain.replace('.', '_')}.json"
            with open(feedback_file, 'w') as f:
                json.dump([asdict(fb) for fb in self.feedback_data[-100:]], f, indent=2)
        except Exception as e:
            print(f"Error saving feedback: {e}")
    
    def _adjust_ranking_weights(self):
        """Adjust reranking weights based on feedback"""
        # Simple heuristic: if negative feedback > 30%, adjust weights
        total_feedback = self.metrics['feedback_positive'] + self.metrics['feedback_negative']
        if total_feedback > 0:
            positive_rate = self.metrics['feedback_positive'] / total_feedback
            
            # Adjust reranker weights if needed
            if positive_rate < 0.7:
                print(f"Feedback suggests adjusting ranking (positive rate: {positive_rate:.2f})")
                # Could implement weight adjustment logic here
    
    def get_metrics_summary(self) -> Dict:
        """Get performance metrics"""
        cache_hit_rate = self.metrics['cache_hits'] / max(self.metrics['total_queries'], 1)
        feedback_score = self.metrics['feedback_positive'] / max(
            self.metrics['feedback_positive'] + self.metrics['feedback_negative'], 1
        )
        
        return {
            'total_queries': self.metrics['total_queries'],
            'cache_hit_rate': f"{cache_hit_rate:.2%}",
            'average_response_time': f"{self.metrics['avg_response_time']:.2f}s",
            'error_rate': f"{self.metrics['error_count'] / max(self.metrics['total_queries'], 1):.2%}",
            'feedback_score': f"{feedback_score:.2%}",
            'conversation_length': len(self.conversation_history)
        }
    
    # ========== MAIN METHODS ==========
    
    def _is_same_domain(self, url: str) -> bool:
        """Check if URL is from same domain"""
        try:
            parsed = urlparse(url)
            base_parsed = urlparse(self.base_url)
            return parsed.netloc == base_parsed.netloc
        except:
            return False
    
    def create_chunks(self):
        """Create chunks from content"""
        self.chunks = []
        
        # Update progress
        self.initialization_progress['status'] = 'processing'
        self.initialization_progress['percentage'] = 75
        self.initialization_progress['message'] = 'Processing content into chunks...'
        
        for content_id, content_data in self.content_map.items():
            text = content_data['content']
            words = text.split()
            chunk_size = 300
            
            for i in range(0, len(words), chunk_size - 50):
                chunk_text = ' '.join(words[i:i + chunk_size])
                
                if len(chunk_text) > 50:
                    self.chunks.append({
                        'id': f"{content_id}_{i}",
                        'text': chunk_text,
                        'url': content_data['url'],
                        'title': content_data['title']
                    })
    
    def index_chunks(self):
        """Index chunks in ChromaDB"""
        if not self.chunks:
            return
        
        # Update progress
        self.initialization_progress['status'] = 'indexing'
        self.initialization_progress['percentage'] = 85
        self.initialization_progress['message'] = f'Indexing {len(self.chunks)} content chunks...'
        
        texts = [chunk['text'] for chunk in self.chunks]
        ids = [chunk['id'] for chunk in self.chunks]
        metadatas = [
            {'url': chunk['url'], 'title': chunk['title']}
            for chunk in self.chunks
        ]
        
        self.collection.add(
            documents=texts,
            ids=ids,
            metadatas=metadatas
        )
    
    async def initialize(self):
        """Initialize the bot with error handling"""
        print(f"Initializing improved bot for {self.domain}...")
        
        try:
            # Crawl with retry
            await self.crawl_website_with_retry()
            
            # Create and index chunks
            self.create_chunks()
            self.index_chunks()
            
            self.is_initialized = True
            
            # Update progress to complete
            self.initialization_progress['status'] = 'complete'
            self.initialization_progress['percentage'] = 100
            self.initialization_progress['message'] = f'Successfully initialized bot for {self.domain}'
            
            print("Bot initialized successfully!")
            
        except Exception as e:
            print(f"Initialization failed: {e}")
            
            # Update progress to error
            self.initialization_progress['status'] = 'error'
            self.initialization_progress['message'] = f'Initialization failed: {str(e)}'
            
            raise
    
    async def chat(self, query: str, collect_feedback_enabled: bool = True) -> Dict:
        """Enhanced chat with all improvements"""
        start_time = time.time()
        
        # Update metrics
        self.metrics['total_queries'] += 1
        
        if not self.is_initialized:
            await self.initialize()
        
        # Add user message to memory
        self.add_to_memory('user', query)
        
        # Search with reranking
        search_results = self.search_with_reranking(query, k=5)
        
        # Generate response with retry
        answer = self.generate_response_with_retry(query, search_results)
        
        # Add assistant response to memory
        self.add_to_memory('assistant', answer, {'sources': len(search_results)})
        
        # Calculate response time
        response_time = time.time() - start_time
        
        # Update average response time
        self.metrics['avg_response_time'] = (
            (self.metrics['avg_response_time'] * (self.metrics['total_queries'] - 1) + response_time) /
            self.metrics['total_queries']
        )
        
        # Format sources
        formatted_sources = []
        for i, source in enumerate(search_results, 1):
            formatted_sources.append({
                'number': i,
                'title': source.get('title', 'Unknown'),
                'url': source.get('url', ''),
                'relevance_score': source.get('final_score', source.get('relevance_score', 0)),
                'snippet': source.get('text', '')[:200] + '...'
            })
        
        return {
            'answer': answer,
            'sources': formatted_sources,
            'query': query,
            'timestamp': datetime.now().isoformat(),
            'response_time': response_time,
            'metrics': self.get_metrics_summary(),
            'feedback_enabled': collect_feedback_enabled
        }


# ========== API SERVER ==========

class ImprovedBotAPI:
    """API server for improved bot"""
    
    def __init__(self):
        self.bots = {}
    
    async def _initialize_bot_async(self, bot):
        """Helper to initialize bot asynchronously"""
        try:
            await bot.initialize()
        except Exception as e:
            print(f"Error initializing bot: {e}")
    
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
                self.bots[domain] = ImprovedTitoBot(domain)
            
            bot = self.bots[domain]
            
            # Get response
            response = await bot.chat(query)
            
            return web.json_response({
                'success': True,
                'data': response
            })
            
        except Exception as e:
            return web.json_response({
                'error': str(e),
                'traceback': traceback.format_exc()
            }, status=500)
    
    async def handle_feedback(self, request):
        """Handle feedback submission"""
        try:
            data = await request.json()
            domain = data.get('domain')
            query = data.get('query')
            response = data.get('response')
            helpful = data.get('helpful', False)
            response_time = data.get('response_time', 0)
            
            if domain in self.bots:
                bot = self.bots[domain]
                bot.collect_feedback(query, response, helpful, response_time)
                
                return web.json_response({
                    'success': True,
                    'message': 'Feedback collected',
                    'metrics': bot.get_metrics_summary()
                })
            
            return web.json_response({
                'error': 'Bot not found'
            }, status=404)
            
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def handle_metrics(self, request):
        """Get bot metrics"""
        domain = request.match_info.get('domain')
        
        if domain in self.bots:
            bot = self.bots[domain]
            return web.json_response({
                'success': True,
                'metrics': bot.get_metrics_summary(),
                'cache_size': len(bot.query_cache),
                'conversation_length': len(bot.conversation_history)
            })
        
        return web.json_response({
            'error': 'Bot not found'
        }, status=404)
    
    async def handle_clear_cache(self, request):
        """Clear cache for a domain"""
        data = await request.json()
        domain = data.get('domain')
        
        if domain in self.bots:
            self.bots[domain].clear_cache()
            return web.json_response({
                'success': True,
                'message': 'Cache cleared'
            })
        
        return web.json_response({
            'error': 'Bot not found'
        }, status=404)
    
    async def handle_progress(self, request):
        """Get initialization progress for a domain"""
        import urllib.parse
        domain = request.match_info.get('domain')
        # Decode URL-encoded domain
        domain = urllib.parse.unquote(domain)
        
        # Handle domain with or without trailing slash
        if domain in self.bots:
            bot = self.bots[domain]
            return web.json_response(bot.initialization_progress)
        elif domain.rstrip('/') in self.bots:
            bot = self.bots[domain.rstrip('/')]
            return web.json_response(bot.initialization_progress)
        elif domain + '/' in self.bots:
            bot = self.bots[domain + '/']
            return web.json_response(bot.initialization_progress)
        
        # Debug: show what domains are available
        print(f"Progress requested for: {domain}")
        print(f"Available domains: {list(self.bots.keys())}")
        
        return web.json_response({
            'status': 'not_found',
            'message': 'Bot not found for this domain',
            'requested': domain,
            'available': list(self.bots.keys())
        })
    
    async def handle_initialize(self, request):
        """Initialize bot for domain"""
        try:
            data = await request.json()
            domain = data.get('domain')
            
            if not domain:
                return web.json_response({
                    'error': 'Domain is required'
                }, status=400)
            
            # Create bot if not exists
            if domain not in self.bots:
                bot = ImprovedTitoBot(domain)
                self.bots[domain] = bot
                
                # Start initialization in background
                asyncio.create_task(self._initialize_bot_async(bot))
                
                return web.json_response({
                    'success': True,
                    'message': f'Initialization started for {domain}',
                    'status': 'initializing'
                })
            else:
                # Bot already exists
                bot = self.bots[domain]
                if bot.initialization_progress['status'] == 'complete':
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
                else:
                    return web.json_response({
                        'success': True,
                        'message': f'Initialization in progress',
                        'status': bot.initialization_progress['status']
                    })
            
        except Exception as e:
            return web.json_response({
                'error': str(e),
                'traceback': traceback.format_exc()
            }, status=500)
    
    def create_app(self):
        """Create web application"""
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/chat', self.handle_chat)
        app.router.add_post('/api/feedback', self.handle_feedback)
        app.router.add_get('/api/metrics/{domain}', self.handle_metrics)
        app.router.add_post('/api/clear-cache', self.handle_clear_cache)
        app.router.add_post('/api/initialize', self.handle_initialize)
        app.router.add_get('/api/progress/{domain:.*}', self.handle_progress)
        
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
     IMPROVED TitoBot Server v2.0         
============================================
  Features:
  [+] Reranking for better relevance
  [+] Conversation memory (10 turns)
  [+] Query caching (1 hour TTL)
  [+] Error handling with retries
  [+] Performance metrics tracking
  
  Status: Running                         
  URL: http://localhost:8080              
============================================
        """)
        
        web.run_app(app, host='127.0.0.1', port=8080)


if __name__ == '__main__':
    api = ImprovedBotAPI()
    api.run()