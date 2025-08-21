"""
ChromaDB Manager for TitoBot
Handles vector storage and retrieval of website content
"""

import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
import logging
from typing import List, Dict, Optional, Any
import hashlib
import json
from datetime import datetime

logger = logging.getLogger(__name__)


class ChromaDBManager:
    """Manages ChromaDB operations for website content storage and retrieval"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.persist_directory = config.get('chromadb', {}).get('persist_directory', './chroma_db')
        self.collection_name = config.get('chromadb', {}).get('collection_name', 'website_content')
        self.chunk_size = config.get('chromadb', {}).get('chunk_size', 1000)
        self.chunk_overlap = config.get('chromadb', {}).get('chunk_overlap', 200)
        
        # Initialize ChromaDB client
        self.client = chromadb.PersistentClient(
            path=self.persist_directory,
            settings=Settings(
                anonymized_telemetry=False,
                allow_reset=True
            )
        )
        
        # Initialize embedding function - use default if sentence-transformers not available
        try:
            self.embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
                model_name=config.get('chromadb', {}).get('embedding_model', 'all-MiniLM-L6-v2')
            )
        except (ImportError, ValueError):
            # Fall back to default embedding function
            logger.warning("Sentence transformers not available, using default embeddings")
            self.embedding_function = embedding_functions.DefaultEmbeddingFunction()
        
        # Get or create collection
        self._init_collection()
    
    def _init_collection(self):
        """Initialize or get existing collection"""
        try:
            self.collection = self.client.get_collection(
                name=self.collection_name,
                embedding_function=self.embedding_function
            )
            logger.info(f"Loaded existing collection: {self.collection_name}")
        except:
            self.collection = self.client.create_collection(
                name=self.collection_name,
                embedding_function=self.embedding_function,
                metadata={"created_at": datetime.now().isoformat()}
            )
            logger.info(f"Created new collection: {self.collection_name}")
    
    def chunk_text(self, text: str) -> List[str]:
        """Split text into chunks with overlap"""
        if not text:
            return []
        
        words = text.split()
        chunks = []
        
        for i in range(0, len(words), self.chunk_size - self.chunk_overlap):
            chunk = ' '.join(words[i:i + self.chunk_size])
            if chunk:
                chunks.append(chunk)
        
        return chunks
    
    def process_scraped_content(self, scraped_data: List[Dict]) -> Dict[str, Any]:
        """Process and prepare scraped content for storage"""
        documents = []
        metadatas = []
        ids = []
        
        for page_data in scraped_data:
            # Combine different text elements
            full_text = f"{page_data.get('title', '')} "
            full_text += f"{page_data.get('description', '')} "
            
            # Add headings
            headings = page_data.get('headings', {})
            for heading_type, heading_list in headings.items():
                full_text += ' '.join(heading_list) + ' '
            
            # Add main content
            full_text += page_data.get('content', '')
            
            # Create chunks
            chunks = self.chunk_text(full_text)
            
            # Process each chunk
            for i, chunk in enumerate(chunks):
                # Generate unique ID
                chunk_id = hashlib.md5(
                    f"{page_data['url']}_{i}_{chunk[:50]}".encode()
                ).hexdigest()
                
                # Prepare metadata
                metadata = {
                    'url': page_data['url'],
                    'title': page_data.get('title', ''),
                    'chunk_index': i,
                    'total_chunks': len(chunks),
                    'scraped_at': page_data.get('scraped_at', ''),
                    'depth': page_data.get('depth', 0),
                    'word_count': len(chunk.split())
                }
                
                # Add structured data if available
                if page_data.get('structured_data'):
                    metadata['has_structured_data'] = True
                    metadata['structured_data'] = json.dumps(page_data['structured_data'])[:500]
                
                documents.append(chunk)
                metadatas.append(metadata)
                ids.append(chunk_id)
        
        return {
            'documents': documents,
            'metadatas': metadatas,
            'ids': ids
        }
    
    def store_website_content(self, scraped_data: List[Dict], domain: str) -> int:
        """Store scraped website content in ChromaDB"""
        logger.info(f"Processing {len(scraped_data)} pages for storage")
        
        # Process content
        processed_data = self.process_scraped_content(scraped_data)
        
        if not processed_data['documents']:
            logger.warning("No content to store")
            return 0
        
        # Store in ChromaDB
        try:
            self.collection.add(
                documents=processed_data['documents'],
                metadatas=processed_data['metadatas'],
                ids=processed_data['ids']
            )
            
            # Update collection metadata
            self.client.update_collection(
                name=self.collection_name,
                metadata={
                    "last_updated": datetime.now().isoformat(),
                    "domain": domain,
                    "total_chunks": len(processed_data['documents'])
                }
            )
            
            logger.info(f"Stored {len(processed_data['documents'])} chunks in ChromaDB")
            return len(processed_data['documents'])
            
        except Exception as e:
            logger.error(f"Error storing content: {str(e)}")
            raise
    
    def search(self, query: str, n_results: int = 5, filter_dict: Optional[Dict] = None) -> Dict:
        """Search for relevant content based on query"""
        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=n_results,
                where=filter_dict
            )
            
            # Format results
            formatted_results = []
            if results['documents'] and results['documents'][0]:
                for i in range(len(results['documents'][0])):
                    formatted_results.append({
                        'content': results['documents'][0][i],
                        'metadata': results['metadatas'][0][i] if results['metadatas'] else {},
                        'distance': results['distances'][0][i] if results['distances'] else None
                    })
            
            return {
                'query': query,
                'results': formatted_results,
                'total_results': len(formatted_results)
            }
            
        except Exception as e:
            logger.error(f"Search error: {str(e)}")
            return {
                'query': query,
                'results': [],
                'error': str(e)
            }
    
    def get_collection_info(self) -> Dict:
        """Get information about the current collection"""
        try:
            count = self.collection.count()
            metadata = self.client.get_collection(self.collection_name).metadata
            
            return {
                'collection_name': self.collection_name,
                'total_documents': count,
                'metadata': metadata,
                'persist_directory': self.persist_directory
            }
        except Exception as e:
            logger.error(f"Error getting collection info: {str(e)}")
            return {
                'error': str(e)
            }
    
    def clear_collection(self):
        """Clear all data from the collection"""
        try:
            self.client.delete_collection(self.collection_name)
            self._init_collection()
            logger.info(f"Cleared collection: {self.collection_name}")
        except Exception as e:
            logger.error(f"Error clearing collection: {str(e)}")
            raise
    
    def update_document(self, doc_id: str, document: str, metadata: Dict):
        """Update a specific document in the collection"""
        try:
            self.collection.update(
                ids=[doc_id],
                documents=[document],
                metadatas=[metadata]
            )
            logger.info(f"Updated document: {doc_id}")
        except Exception as e:
            logger.error(f"Error updating document: {str(e)}")
            raise