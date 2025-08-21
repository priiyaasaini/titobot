"""
Main TitoBot Chatbot Handler
Orchestrates the entire pipeline: scraping, indexing, retrieval, reranking, and response generation
"""

import asyncio
from typing import Dict, List, Optional
from datetime import datetime
import json
import os
import pickle
from dataclasses import dataclass, asdict

from ..scrapers.website_scraper import WebsiteScraper, IncrementalScraper
from ..retrievers.hybrid_retriever import HybridRetriever
from ..retrievers.reranker import CrossEncoderReranker
from .claude_client import ClaudeRAGClient, ClaudeConfig
from .chunker import ContentChunker


@dataclass
class ChatMessage:
    """Structure for chat messages"""
    role: str  # 'user' or 'assistant'
    content: str
    timestamp: str
    metadata: Optional[Dict] = None


@dataclass
class ChatResponse:
    """Structure for chatbot responses"""
    answer: str
    sources: List[Dict]
    query: str
    timestamp: str
    processing_time: float
    metadata: Optional[Dict] = None


class TitoBot:
    """Main TitoBot class that orchestrates the entire chatbot pipeline"""
    
    def __init__(
        self,
        domain: str,
        config_path: Optional[str] = None,
        cache_dir: str = "./titobot_cache"
    ):
        self.domain = domain
        self.cache_dir = cache_dir
        self.config = self._load_config(config_path)
        
        # Create cache directory
        os.makedirs(cache_dir, exist_ok=True)
        os.makedirs(f"{cache_dir}/indexes", exist_ok=True)
        
        # Initialize components
        self.scraper = IncrementalScraper(
            domain=domain,
            cache_file=f"{cache_dir}/{domain.replace('.', '_')}_content.json",
            max_pages=self.config.get('max_pages', 500),
            max_depth=self.config.get('max_depth', 5)
        )
        
        self.chunker = ContentChunker(
            chunk_size=self.config.get('chunk_size', 512),
            overlap=self.config.get('chunk_overlap', 50)
        )
        
        self.retriever = HybridRetriever(
            collection_name=f"titobot_{domain.replace('.', '_')}",
            embedding_model=self.config.get('embedding_model', 'all-MiniLM-L6-v2'),
            semantic_weight=self.config.get('semantic_weight', 0.6),
            keyword_weight=self.config.get('keyword_weight', 0.4)
        )
        
        self.reranker = CrossEncoderReranker(
            model_name=self.config.get('reranker_model', 'cross-encoder/ms-marco-MiniLM-L-6-v2')
        )
        
        # Initialize Claude client with API key from environment
        import os
        api_key = os.environ.get('ANTHROPIC_API_KEY', '')
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY environment variable not set")
        
        claude_config = ClaudeConfig(
            api_key=api_key,
            model=self.config.get('llm_model', 'claude-3-sonnet-20240229'),
            max_tokens=self.config.get('max_tokens', 1000),
            temperature=self.config.get('temperature', 0.7)
        )
        self.llm_client = ClaudeRAGClient(claude_config)
        
        # State
        self.is_initialized = False
        self.conversation_history: List[ChatMessage] = []
        self.index_metadata = {}
    
    def _load_config(self, config_path: Optional[str]) -> Dict:
        """Load configuration from file or use defaults"""
        
        default_config = {
            'max_pages': 500,
            'max_depth': 5,
            'chunk_size': 512,
            'chunk_overlap': 50,
            'embedding_model': 'all-MiniLM-L6-v2',
            'reranker_model': 'cross-encoder/ms-marco-MiniLM-L-6-v2',
            'llm_model': 'claude-3-sonnet-20240229',
            'max_tokens': 1000,
            'temperature': 0.7,
            'semantic_weight': 0.6,
            'keyword_weight': 0.4,
            'top_k_retrieval': 20,
            'top_k_rerank': 5
        }
        
        if config_path and os.path.exists(config_path):
            with open(config_path, 'r') as f:
                user_config = json.load(f)
                default_config.update(user_config)
        
        return default_config
    
    async def initialize(self, force_reindex: bool = False):
        """Initialize the chatbot by crawling and indexing the website"""
        
        start_time = datetime.now()
        
        # Check if index exists
        index_file = f"{self.cache_dir}/indexes/{self.domain.replace('.', '_')}_index.pkl"
        
        if os.path.exists(index_file) and not force_reindex:
            print(f"Loading existing index for {self.domain}...")
            self._load_index(index_file)
            self.is_initialized = True
            return
        
        print(f"Initializing TitoBot for {self.domain}...")
        
        # Step 1: Crawl website
        print("Step 1/3: Crawling website...")
        crawl_result = await self.scraper.crawl()
        
        if isinstance(crawl_result, dict) and 'all_content' in crawl_result:
            content_map = crawl_result['all_content']
            print(f"  - Crawled {len(content_map)} pages")
            print(f"  - New pages: {len(crawl_result.get('new_pages', []))}")
            print(f"  - Updated pages: {len(crawl_result.get('updated_pages', []))}")
        else:
            content_map = crawl_result
            print(f"  - Crawled {len(content_map)} pages")
        
        # Step 2: Chunk content
        print("Step 2/3: Chunking content...")
        chunks = self.chunker.chunk_content(content_map)
        print(f"  - Created {len(chunks)} chunks")
        
        # Step 3: Index chunks
        print("Step 3/3: Indexing chunks...")
        self.retriever.index_documents(chunks)
        print(f"  - Indexed {len(chunks)} chunks in hybrid retriever")
        
        # Save index metadata
        self.index_metadata = {
            'domain': self.domain,
            'num_pages': len(content_map),
            'num_chunks': len(chunks),
            'indexed_at': datetime.now().isoformat(),
            'config': self.config
        }
        
        self._save_index(index_file)
        
        elapsed = (datetime.now() - start_time).total_seconds()
        print(f"\nInitialization complete in {elapsed:.1f} seconds!")
        self.is_initialized = True
    
    def _save_index(self, index_file: str):
        """Save index metadata to disk"""
        with open(index_file, 'wb') as f:
            pickle.dump(self.index_metadata, f)
    
    def _load_index(self, index_file: str):
        """Load index metadata from disk"""
        with open(index_file, 'rb') as f:
            self.index_metadata = pickle.load(f)
    
    async def chat(
        self,
        query: str,
        stream: bool = False,
        include_sources: bool = True
    ) -> ChatResponse:
        """Process a chat query and return response"""
        
        if not self.is_initialized:
            await self.initialize()
        
        start_time = datetime.now()
        
        # Add user message to history
        self.conversation_history.append(ChatMessage(
            role='user',
            content=query,
            timestamp=datetime.now().isoformat()
        ))
        
        # Step 1: Retrieve relevant chunks
        print(f"\nProcessing query: {query}")
        print("Retrieving relevant content...")
        
        search_results = self.retriever.search(
            query=query,
            k=self.config.get('top_k_retrieval', 20),
            rerank=False  # We'll rerank separately
        )
        
        print(f"  - Retrieved {len(search_results)} chunks")
        
        # Step 2: Rerank results
        print("Reranking results...")
        reranked_results = self.reranker.rerank(
            query=query,
            documents=search_results,
            top_k=self.config.get('top_k_rerank', 5)
        )
        
        print(f"  - Reranked to top {len(reranked_results)} chunks")
        
        # Step 3: Generate response with Claude
        print("Generating response...")
        
        if stream:
            # Streaming response
            response_text = ""
            async for chunk in self.llm_client.generate_response_stream(
                query=query,
                contexts=reranked_results,
                conversation_history=[asdict(msg) for msg in self.conversation_history[-10:]],
                domain=self.domain
            ):
                response_text += chunk
                yield chunk
            
            # Create response object
            response = ChatResponse(
                answer=response_text,
                sources=self._extract_sources(reranked_results) if include_sources else [],
                query=query,
                timestamp=datetime.now().isoformat(),
                processing_time=(datetime.now() - start_time).total_seconds()
            )
        else:
            # Non-streaming response
            llm_response = await self.llm_client.generate_rag_response(
                query=query,
                retrieved_chunks=search_results,
                reranked_chunks=reranked_results,
                domain=self.domain,
                include_citations=include_sources
            )
            
            response = ChatResponse(
                answer=llm_response['answer'],
                sources=llm_response.get('sources', []) if include_sources else [],
                query=query,
                timestamp=datetime.now().isoformat(),
                processing_time=(datetime.now() - start_time).total_seconds(),
                metadata=llm_response.get('usage')
            )
        
        # Add assistant message to history
        self.conversation_history.append(ChatMessage(
            role='assistant',
            content=response.answer,
            timestamp=response.timestamp,
            metadata={'sources': response.sources}
        ))
        
        print(f"  - Response generated in {response.processing_time:.1f} seconds")
        
        return response
    
    def _extract_sources(self, reranked_results) -> List[Dict]:
        """Extract source information from reranked results"""
        sources = []
        
        for i, result in enumerate(reranked_results[:5], 1):
            sources.append({
                'number': i,
                'title': result.title,
                'url': result.url,
                'relevance_score': result.final_score,
                'snippet': result.text[:200] + "..." if len(result.text) > 200 else result.text
            })
        
        return sources
    
    def clear_history(self):
        """Clear conversation history"""
        self.conversation_history = []
    
    def get_history(self) -> List[Dict]:
        """Get conversation history"""
        return [asdict(msg) for msg in self.conversation_history]
    
    def get_stats(self) -> Dict:
        """Get chatbot statistics"""
        return {
            'domain': self.domain,
            'is_initialized': self.is_initialized,
            'index_metadata': self.index_metadata,
            'conversation_length': len(self.conversation_history),
            'config': self.config
        }


class TitoBotManager:
    """Manager for multiple TitoBot instances"""
    
    def __init__(self, cache_dir: str = "./titobot_cache"):
        self.cache_dir = cache_dir
        self.bots: Dict[str, TitoBot] = {}
    
    async def get_or_create_bot(self, domain: str) -> TitoBot:
        """Get existing bot or create new one for domain"""
        
        if domain not in self.bots:
            self.bots[domain] = TitoBot(
                domain=domain,
                cache_dir=self.cache_dir
            )
            await self.bots[domain].initialize()
        
        return self.bots[domain]
    
    def list_bots(self) -> List[str]:
        """List all active bot domains"""
        return list(self.bots.keys())
    
    def remove_bot(self, domain: str):
        """Remove bot from memory"""
        if domain in self.bots:
            del self.bots[domain]


if __name__ == "__main__":
    # Example usage
    async def test_chatbot():
        # Initialize chatbot for a domain
        bot = TitoBot("example.com")
        await bot.initialize()
        
        # Chat with the bot
        response = await bot.chat("What is this website about?")
        
        print(f"\nQuery: {response.query}")
        print(f"Answer: {response.answer}")
        print(f"\nSources:")
        for source in response.sources:
            print(f"  {source['number']}. {source['title']} ({source['relevance_score']:.3f})")
            print(f"     {source['url']}")
    
    # Run test
    asyncio.run(test_chatbot())