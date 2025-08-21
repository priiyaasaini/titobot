"""
AI-Powered Universal Bot
Uses Gemini API and ChromaDB for intelligent data extraction from any webpage
Works exactly like improved_bot.py but for ANY website you visit
"""

import asyncio
import aiohttp
from aiohttp import web
from aiohttp_cors import setup, ResourceOptions
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
import json
import hashlib
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import time
from dataclasses import dataclass, asdict
from collections import deque
import re
from functools import lru_cache
import os


# Configure Gemini API
genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")


@dataclass
class ConversationTurn:
    """Represents a single conversation turn"""
    role: str  # 'user' or 'assistant'
    content: str
    timestamp: str
    metadata: Optional[Dict] = None


@dataclass
class ExtractedInfo:
    """Structured information extracted from webpage"""
    url: str
    domain: str
    title: str
    raw_text: str
    ai_summary: str
    extracted_data: Dict
    timestamp: str
    relevance_score: float = 0.0


class SimpleReranker:
    """Lightweight reranker using semantic similarity"""
    
    def rerank(self, query: str, results: List[Dict], top_k: int = 5) -> List[Dict]:
        """Rerank results based on query-document similarity"""
        if not results:
            return []
        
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
            
            # Position score (prefer matches at beginning)
            position_score = 1.0
            for word in query_words:
                if word in text[:200]:
                    position_score += 0.2
            
            # Combine scores
            original_score = result.get('relevance_score', result.get('score', 0))
            rerank_score = (
                original_score * 0.3 +
                text_overlap * 0.3 +
                title_overlap * 0.2 * title_boost +
                position_score * 0.2
            )
            
            result['final_score'] = rerank_score
            reranked.append(result)
        
        reranked.sort(key=lambda x: x['final_score'], reverse=True)
        return reranked[:top_k]


class AIUniversalBot:
    """AI-powered bot that understands any webpage content"""
    
    def __init__(self):
        # Initialize Gemini model
        self.gemini_model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Initialize ChromaDB
        self.chroma_client = chromadb.PersistentClient(
            path="./ai_universal_chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Create or get collection
        try:
            self.collection = self.chroma_client.get_collection("universal_pages")
        except:
            self.collection = self.chroma_client.create_collection(
                name="universal_pages",
                metadata={"type": "ai_universal"}
            )
        
        # Initialize reranker
        self.reranker = SimpleReranker()
        
        # Conversation memory (keep last 10 turns per domain)
        self.conversations = {}  # domain -> deque of ConversationTurn
        
        # Query cache
        self.query_cache = {}
        self.cache_timestamps = {}
        self.cache_ttl = 3600  # 1 hour
        
        # Metrics
        self.metrics = {
            'total_queries': 0,
            'cache_hits': 0,
            'pages_processed': 0,
            'avg_response_time': 0,
            'response_times': deque(maxlen=100)
        }
        
        # Stored webpage data
        self.webpage_data = {}  # domain -> List[ExtractedInfo]
    
    async def process_webpage(self, data: Dict) -> ExtractedInfo:
        """Process webpage data using AI for intelligent extraction"""
        url = data.get('url', '')
        domain = data.get('domain', '')
        title = data.get('pageTitle', '')
        
        # Combine all text from the page
        raw_text = ""
        
        # Add extracted text
        for item in data.get('extractedText', []):
            if isinstance(item, dict):
                raw_text += item.get('text', '') + "\n"
        
        # Add table data
        for table in data.get('tables', []):
            if 'headers' in table:
                raw_text += "Table: " + ", ".join(table['headers']) + "\n"
            for row in table.get('rows', []):
                raw_text += str(row) + "\n"
        
        # Add leave data if present
        leave_data = data.get('leaveData', {})
        if leave_data:
            raw_text += f"\nLeave Information:\n"
            for key, value in leave_data.items():
                raw_text += f"- {key}: {value}\n"
        
        # Add points data if present
        points_data = data.get('pointsData', {})
        if points_data:
            raw_text += f"\nPoints/Rewards:\n"
            for key, value in points_data.items():
                raw_text += f"- {key}: {value}\n"
        
        # Use Gemini to understand and extract structured information
        prompt = f"""Analyze this webpage content and extract structured information.
        
URL: {url}
Domain: {domain}
Title: {title}

Content:
{raw_text[:3000]}  # Limit to 3000 chars for API

Please extract and structure the following information if available:
1. Employee information (name, ID, department, manager)
2. Leave balances (sick days, vacation days, personal days, PTO)
3. Points or rewards balances
4. Important dates or deadlines
5. Key numbers or metrics
6. Any other relevant employee data

Provide a JSON response with the extracted data and a brief summary.
Format:
{{
    "summary": "Brief description of the page content",
    "employee_info": {{}},
    "leave_balances": {{}},
    "points_rewards": {{}},
    "important_dates": [],
    "key_metrics": {{}},
    "other_data": {{}}
}}"""
        
        try:
            # Get AI analysis
            response = self.gemini_model.generate_content(prompt)
            ai_text = response.text
            
            # Try to parse JSON from response
            extracted_data = {}
            ai_summary = ai_text
            
            # Extract JSON if present in response
            json_match = re.search(r'\{.*\}', ai_text, re.DOTALL)
            if json_match:
                try:
                    extracted_data = json.loads(json_match.group())
                    ai_summary = extracted_data.get('summary', ai_text)
                except:
                    pass
            
            # Create ExtractedInfo object
            info = ExtractedInfo(
                url=url,
                domain=domain,
                title=title,
                raw_text=raw_text[:1000],  # Store first 1000 chars
                ai_summary=ai_summary,
                extracted_data=extracted_data,
                timestamp=datetime.now().isoformat()
            )
            
            # Store in webpage data
            if domain not in self.webpage_data:
                self.webpage_data[domain] = []
            self.webpage_data[domain].append(info)
            
            # Index in ChromaDB
            self._index_webpage(info)
            
            self.metrics['pages_processed'] += 1
            
            return info
            
        except Exception as e:
            print(f"AI processing error: {e}")
            # Fallback to basic extraction
            return ExtractedInfo(
                url=url,
                domain=domain,
                title=title,
                raw_text=raw_text[:1000],
                ai_summary="Could not process with AI",
                extracted_data={"raw_leave_data": leave_data, "raw_points_data": points_data},
                timestamp=datetime.now().isoformat()
            )
    
    def _index_webpage(self, info: ExtractedInfo):
        """Index webpage content in ChromaDB for vector search"""
        # Create chunks from the content
        chunks = []
        metadatas = []
        ids = []
        
        # Index summary
        chunks.append(info.ai_summary)
        metadatas.append({
            "url": info.url,
            "domain": info.domain,
            "title": info.title,
            "type": "summary",
            "timestamp": info.timestamp
        })
        ids.append(f"{info.domain}_{hashlib.md5(info.url.encode()).hexdigest()}_summary")
        
        # Index extracted data as text
        if info.extracted_data:
            for key, value in info.extracted_data.items():
                if isinstance(value, dict):
                    for subkey, subvalue in value.items():
                        chunk = f"{key} - {subkey}: {subvalue}"
                        chunks.append(chunk)
                        metadatas.append({
                            "url": info.url,
                            "domain": info.domain,
                            "type": "extracted_data",
                            "field": f"{key}.{subkey}"
                        })
                        ids.append(f"{info.domain}_{key}_{subkey}_{len(chunks)}")
                else:
                    chunk = f"{key}: {value}"
                    chunks.append(chunk)
                    metadatas.append({
                        "url": info.url,
                        "domain": info.domain,
                        "type": "extracted_data",
                        "field": key
                    })
                    ids.append(f"{info.domain}_{key}_{len(chunks)}")
        
        # Add raw text chunks
        text_chunks = info.raw_text.split('\n')
        for i, chunk in enumerate(text_chunks[:10]):  # Limit to 10 chunks
            if chunk.strip():
                chunks.append(chunk)
                metadatas.append({
                    "url": info.url,
                    "domain": info.domain,
                    "type": "raw_text",
                    "position": i
                })
                ids.append(f"{info.domain}_text_{i}_{len(chunks)}")
        
        # Upsert to ChromaDB
        if chunks:
            self.collection.upsert(
                documents=chunks,
                metadatas=metadatas,
                ids=ids
            )
            print(f"Indexed {len(chunks)} chunks for {info.domain}")
    
    def search(self, query: str, domain: Optional[str] = None, k: int = 10) -> List[Dict]:
        """Search indexed content using vector similarity"""
        # Check cache
        cache_key = hashlib.md5(f"{query}_{domain}_{k}".encode()).hexdigest()
        if cache_key in self.query_cache:
            timestamp = self.cache_timestamps.get(cache_key, 0)
            if time.time() - timestamp < self.cache_ttl:
                self.metrics['cache_hits'] += 1
                return self.query_cache[cache_key]
        
        # Search in ChromaDB
        where_clause = {"domain": domain} if domain else None
        
        results = self.collection.query(
            query_texts=[query],
            n_results=min(k * 2, 20),  # Get more for reranking
            where=where_clause
        )
        
        if not results['documents'][0]:
            return []
        
        # Process results
        search_results = []
        for i, doc in enumerate(results['documents'][0]):
            metadata = results['metadatas'][0][i]
            distance = results['distances'][0][i] if 'distances' in results else 0
            
            search_results.append({
                'text': doc,
                'url': metadata.get('url', ''),
                'title': metadata.get('title', ''),
                'domain': metadata.get('domain', ''),
                'type': metadata.get('type', ''),
                'score': 1 - distance,
                'relevance_score': 1 - distance
            })
        
        # Rerank results
        reranked = self.reranker.rerank(query, search_results, k)
        
        # Cache results
        self.query_cache[cache_key] = reranked
        self.cache_timestamps[cache_key] = time.time()
        
        return reranked
    
    async def chat(self, query: str, domain: Optional[str] = None) -> Dict:
        """Chat with AI about webpage data"""
        start_time = time.time()
        self.metrics['total_queries'] += 1
        
        # Get or create conversation history for domain
        if domain not in self.conversations:
            self.conversations[domain] = deque(maxlen=10)
        
        conversation = self.conversations[domain]
        
        # Add user query to conversation
        conversation.append(ConversationTurn(
            role='user',
            content=query,
            timestamp=datetime.now().isoformat()
        ))
        
        # Search for relevant content
        search_results = self.search(query, domain, k=5)
        
        # Build context from search results
        context = "Relevant information from indexed webpages:\n\n"
        for i, result in enumerate(search_results[:3], 1):
            context += f"{i}. From {result['domain']} ({result['type']}):\n"
            context += f"   {result['text']}\n\n"
        
        # Add recent webpage data if available
        if domain and domain in self.webpage_data:
            recent_data = self.webpage_data[domain][-1] if self.webpage_data[domain] else None
            if recent_data:
                context += f"\nMost recent data from {domain}:\n"
                context += f"Summary: {recent_data.ai_summary}\n"
                if recent_data.extracted_data:
                    context += f"Extracted: {json.dumps(recent_data.extracted_data, indent=2)}\n"
        
        # Build conversation context
        conv_context = ""
        if len(conversation) > 1:
            conv_context = "\nRecent conversation:\n"
            for turn in list(conversation)[-3:-1]:  # Last 2 turns before current
                conv_context += f"{turn.role}: {turn.content[:200]}\n"
        
        # Generate response with Gemini
        prompt = f"""You are an intelligent assistant helping users understand data from their webpages.
You have access to information extracted from various webpages they've visited.

{conv_context}

{context}

User Question: {query}

Provide a helpful, accurate, and conversational response. If you have specific data (like leave balances, points, etc.), provide exact numbers.
If information is not available, say so clearly but offer to help in other ways."""
        
        try:
            response = self.gemini_model.generate_content(prompt)
            response_text = response.text
            
            # Add assistant response to conversation
            conversation.append(ConversationTurn(
                role='assistant',
                content=response_text,
                timestamp=datetime.now().isoformat()
            ))
            
            # Record metrics
            response_time = time.time() - start_time
            self.metrics['response_times'].append(response_time)
            
            return {
                'response': response_text,
                'sources': [{'domain': r['domain'], 'url': r['url']} for r in search_results[:3]],
                'response_time': response_time,
                'cached': cache_key in self.query_cache if 'cache_key' in locals() else False,
                'metrics': {
                    'total_queries': self.metrics['total_queries'],
                    'cache_hit_rate': self.metrics['cache_hits'] / max(self.metrics['total_queries'], 1),
                    'pages_processed': self.metrics['pages_processed']
                }
            }
            
        except Exception as e:
            print(f"Chat error: {e}")
            return {
                'response': f"I encountered an error processing your request: {str(e)}",
                'error': True,
                'response_time': time.time() - start_time
            }
    
    def get_metrics_summary(self) -> Dict:
        """Get performance metrics"""
        cache_hit_rate = self.metrics['cache_hits'] / max(self.metrics['total_queries'], 1)
        avg_response_time = (
            sum(self.metrics['response_times']) / len(self.metrics['response_times'])
            if self.metrics['response_times'] else 0
        )
        
        return {
            'total_queries': self.metrics['total_queries'],
            'cache_hit_rate': f"{cache_hit_rate:.2%}",
            'average_response_time': f"{avg_response_time:.2f}s",
            'pages_processed': self.metrics['pages_processed'],
            'domains_tracked': len(self.webpage_data),
            'total_indexed_chunks': self.collection.count()
        }


class AIUniversalAPI:
    """API server for AI Universal Bot"""
    
    def __init__(self):
        self.bot = AIUniversalBot()
    
    async def handle_webpage_data(self, request):
        """Receive and process webpage data from extension"""
        try:
            data = await request.json()
            
            # Process with AI
            info = await self.bot.process_webpage(data)
            
            return web.json_response({
                'success': True,
                'domain': info.domain,
                'summary': info.ai_summary,
                'extracted': info.extracted_data,
                'timestamp': info.timestamp
            })
            
        except Exception as e:
            print(f"Error processing webpage: {e}")
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_chat(self, request):
        """Handle chat requests"""
        try:
            data = await request.json()
            query = data.get('query', '')
            domain = data.get('domain')  # Optional domain filter
            
            result = await self.bot.chat(query, domain)
            return web.json_response(result)
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_search(self, request):
        """Handle search requests"""
        try:
            data = await request.json()
            query = data.get('query', '')
            domain = data.get('domain')
            k = data.get('k', 5)
            
            results = self.bot.search(query, domain, k)
            
            return web.json_response({
                'results': results,
                'count': len(results)
            })
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_metrics(self, request):
        """Get bot metrics"""
        return web.json_response(self.bot.get_metrics_summary())
    
    async def handle_status(self, request):
        """Get bot status"""
        return web.json_response({
            'status': 'online',
            'domains_tracked': list(self.bot.webpage_data.keys()),
            'total_pages': self.bot.metrics['pages_processed'],
            'indexed_chunks': self.bot.collection.count()
        })
    
    async def handle_clear_cache(self, request):
        """Clear query cache"""
        self.bot.query_cache.clear()
        self.bot.cache_timestamps.clear()
        return web.json_response({'success': True, 'message': 'Cache cleared'})
    
    def run(self):
        """Run the API server"""
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/ai/webpage', self.handle_webpage_data)
        app.router.add_post('/api/ai/chat', self.handle_chat)
        app.router.add_post('/api/ai/search', self.handle_search)
        app.router.add_get('/api/ai/metrics', self.handle_metrics)
        app.router.add_get('/api/ai/status', self.handle_status)
        app.router.add_post('/api/ai/clear-cache', self.handle_clear_cache)
        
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
                allow_methods="*",
                max_age=3600
            )
        })
        
        for route in list(app.router.routes()):
            cors.add(route)
        
        print("""
============================================
     AI Universal Bot v1.0         
============================================
  Powered by Gemini AI & ChromaDB
  
  Features:
  [+] AI-powered webpage understanding
  [+] Vector search with ChromaDB
  [+] Hybrid search with reranking
  [+] Conversation memory
  [+] Works on ANY website
  
  Status: Running                         
  URL: http://localhost:8084              
============================================
        """)
        
        web.run_app(app, host='127.0.0.1', port=8084)


if __name__ == '__main__':
    api = AIUniversalAPI()
    api.run()