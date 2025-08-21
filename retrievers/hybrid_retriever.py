"""
Hybrid Retrieval System
Combines semantic search (vector DB) and keyword search (BM25) with reranking
"""

import numpy as np
from typing import List, Dict, Tuple, Optional
import pickle
import os
from dataclasses import dataclass

# Try to import optional packages
try:
    from sentence_transformers import SentenceTransformer
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False
    print("Warning: sentence-transformers not installed. Using basic embeddings.")

try:
    from rank_bm25 import BM25Okapi
    HAS_BM25 = True
except ImportError:
    HAS_BM25 = False
    print("Warning: rank-bm25 not installed. Using simple keyword matching.")

try:
    import chromadb
    from chromadb.config import Settings
    HAS_CHROMADB = True
except ImportError:
    HAS_CHROMADB = False
    print("Warning: ChromaDB not installed. Using in-memory storage.")

try:
    import faiss
    HAS_FAISS = True
except ImportError:
    HAS_FAISS = False


@dataclass
class Document:
    """Document structure for retrieval"""
    id: str
    text: str
    url: str
    title: str
    metadata: Dict
    embedding: Optional[np.ndarray] = None


class HybridRetriever:
    """Hybrid retrieval combining semantic and keyword search"""
    
    def __init__(
        self, 
        collection_name: str,
        embedding_model: str = "all-MiniLM-L6-v2",
        semantic_weight: float = 0.6,
        keyword_weight: float = 0.4
    ):
        self.collection_name = collection_name
        self.semantic_weight = semantic_weight
        self.keyword_weight = keyword_weight
        
        # Initialize embedding model
        print(f"Loading embedding model: {embedding_model}")
        self.embedding_model = SentenceTransformer(embedding_model)
        
        # Initialize vector store (ChromaDB)
        self.chroma_client = chromadb.PersistentClient(
            path="./chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        self.collection = self.chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"}
        )
        
        # Initialize BM25 components
        self.bm25 = None
        self.documents = []
        self.doc_texts = []
        
        # FAISS index for fast similarity search (optional, for large-scale)
        self.faiss_index = None
        self.use_faiss = False
        
    def index_documents(self, documents: List[Dict]):
        """Index documents for both semantic and keyword search"""
        
        print(f"Indexing {len(documents)} documents...")
        
        # Prepare documents
        self.documents = []
        self.doc_texts = []
        
        # Prepare data for ChromaDB
        texts = []
        embeddings = []
        metadatas = []
        ids = []
        
        for i, doc in enumerate(documents):
            doc_id = doc.get('id', f"doc_{i}")
            text = doc['text']
            
            # Create Document object
            document = Document(
                id=doc_id,
                text=text,
                url=doc.get('url', ''),
                title=doc.get('title', ''),
                metadata=doc.get('metadata', {})
            )
            
            self.documents.append(document)
            self.doc_texts.append(text)
            
            # Generate embedding
            embedding = self.embedding_model.encode(text, convert_to_numpy=True)
            document.embedding = embedding
            
            # Prepare for ChromaDB
            texts.append(text)
            embeddings.append(embedding.tolist())
            metadatas.append({
                'url': document.url,
                'title': document.title,
                **document.metadata
            })
            ids.append(doc_id)
        
        # Index in ChromaDB
        print("Indexing in ChromaDB...")
        self.collection.add(
            documents=texts,
            embeddings=embeddings,
            metadatas=metadatas,
            ids=ids
        )
        
        # Create BM25 index
        print("Creating BM25 index...")
        tokenized_docs = [doc.lower().split() for doc in self.doc_texts]
        self.bm25 = BM25Okapi(tokenized_docs)
        
        # Optionally create FAISS index for large-scale
        if len(documents) > 10000:
            self._create_faiss_index(documents)
        
        # Save BM25 index
        self._save_bm25_index()
        
        print(f"Indexing complete!")
    
    def _create_faiss_index(self, documents: List[Dict]):
        """Create FAISS index for fast similarity search"""
        print("Creating FAISS index...")
        
        # Stack all embeddings
        embeddings = np.array([doc.embedding for doc in self.documents])
        
        # Create FAISS index
        dimension = embeddings.shape[1]
        self.faiss_index = faiss.IndexFlatIP(dimension)  # Inner product for cosine similarity
        
        # Normalize embeddings for cosine similarity
        faiss.normalize_L2(embeddings)
        
        # Add to index
        self.faiss_index.add(embeddings)
        self.use_faiss = True
        
        # Save FAISS index
        faiss.write_index(self.faiss_index, f"faiss_{self.collection_name}.index")
    
    def _save_bm25_index(self):
        """Save BM25 index to disk"""
        with open(f"bm25_{self.collection_name}.pkl", 'wb') as f:
            pickle.dump({
                'bm25': self.bm25,
                'documents': self.documents,
                'doc_texts': self.doc_texts
            }, f)
    
    def _load_bm25_index(self):
        """Load BM25 index from disk"""
        try:
            with open(f"bm25_{self.collection_name}.pkl", 'rb') as f:
                data = pickle.load(f)
                self.bm25 = data['bm25']
                self.documents = data['documents']
                self.doc_texts = data['doc_texts']
                return True
        except:
            return False
    
    def search(
        self, 
        query: str, 
        k: int = 10,
        rerank: bool = True
    ) -> List[Dict]:
        """Perform hybrid search combining semantic and keyword results"""
        
        # Load BM25 index if not loaded
        if self.bm25 is None:
            if not self._load_bm25_index():
                raise ValueError("No index found. Please index documents first.")
        
        # 1. Semantic Search
        semantic_results = self._semantic_search(query, k * 2)
        
        # 2. Keyword Search (BM25)
        keyword_results = self._keyword_search(query, k * 2)
        
        # 3. Merge and score results
        merged_results = self._merge_results(semantic_results, keyword_results)
        
        # 4. Optional reranking (will be done in separate module)
        if rerank:
            # Placeholder for reranking
            pass
        
        return merged_results[:k]
    
    def _semantic_search(self, query: str, k: int) -> List[Dict]:
        """Perform semantic search using vector similarity"""
        
        # Generate query embedding
        query_embedding = self.embedding_model.encode(query, convert_to_numpy=True)
        
        if self.use_faiss and self.faiss_index:
            # Use FAISS for search
            query_vec = np.array([query_embedding])
            faiss.normalize_L2(query_vec)
            
            scores, indices = self.faiss_index.search(query_vec, k)
            
            results = []
            for idx, score in zip(indices[0], scores[0]):
                if idx < len(self.documents):
                    doc = self.documents[idx]
                    results.append({
                        'id': doc.id,
                        'text': doc.text,
                        'url': doc.url,
                        'title': doc.title,
                        'metadata': doc.metadata,
                        'semantic_score': float(score)
                    })
        else:
            # Use ChromaDB for search
            search_results = self.collection.query(
                query_embeddings=[query_embedding.tolist()],
                n_results=k
            )
            
            results = []
            if search_results['documents'] and len(search_results['documents']) > 0:
                for i, doc_text in enumerate(search_results['documents'][0]):
                    results.append({
                        'id': search_results['ids'][0][i],
                        'text': doc_text,
                        'url': search_results['metadatas'][0][i].get('url', ''),
                        'title': search_results['metadatas'][0][i].get('title', ''),
                        'metadata': search_results['metadatas'][0][i],
                        'semantic_score': 1.0 - search_results['distances'][0][i]
                    })
        
        return results
    
    def _keyword_search(self, query: str, k: int) -> List[Dict]:
        """Perform keyword search using BM25"""
        
        if not self.bm25:
            return []
        
        # Tokenize query
        query_tokens = query.lower().split()
        
        # Get BM25 scores
        scores = self.bm25.get_scores(query_tokens)
        
        # Get top k indices
        top_indices = np.argsort(scores)[::-1][:k]
        
        results = []
        for idx in top_indices:
            if idx < len(self.documents) and scores[idx] > 0:
                doc = self.documents[idx]
                results.append({
                    'id': doc.id,
                    'text': doc.text,
                    'url': doc.url,
                    'title': doc.title,
                    'metadata': doc.metadata,
                    'keyword_score': float(scores[idx])
                })
        
        return results
    
    def _merge_results(
        self, 
        semantic_results: List[Dict], 
        keyword_results: List[Dict]
    ) -> List[Dict]:
        """Merge semantic and keyword results with weighted scoring"""
        
        # Create a map to store merged results
        results_map = {}
        
        # Process semantic results
        for result in semantic_results:
            doc_id = result['id']
            results_map[doc_id] = {
                **result,
                'semantic_score': result.get('semantic_score', 0),
                'keyword_score': 0,
                'combined_score': result.get('semantic_score', 0) * self.semantic_weight
            }
        
        # Process keyword results
        for result in keyword_results:
            doc_id = result['id']
            
            if doc_id in results_map:
                # Update existing result
                results_map[doc_id]['keyword_score'] = result.get('keyword_score', 0)
                # Recalculate combined score
                results_map[doc_id]['combined_score'] = (
                    results_map[doc_id]['semantic_score'] * self.semantic_weight +
                    result.get('keyword_score', 0) * self.keyword_weight
                )
            else:
                # Add new result
                results_map[doc_id] = {
                    **result,
                    'semantic_score': 0,
                    'keyword_score': result.get('keyword_score', 0),
                    'combined_score': result.get('keyword_score', 0) * self.keyword_weight
                }
        
        # Sort by combined score
        sorted_results = sorted(
            results_map.values(),
            key=lambda x: x['combined_score'],
            reverse=True
        )
        
        return sorted_results


class LangChainHybridRetriever:
    """Alternative implementation using LangChain for simplified setup"""
    
    def __init__(self, collection_name: str):
        from langchain.retrievers import EnsembleRetriever
        from langchain_community.retrievers import BM25Retriever
        from langchain.vectorstores import Chroma
        from langchain.embeddings import HuggingFaceEmbeddings
        
        self.collection_name = collection_name
        self.embeddings = HuggingFaceEmbeddings(
            model_name="all-MiniLM-L6-v2"
        )
        self.vectorstore = None
        self.bm25_retriever = None
        self.ensemble_retriever = None
    
    def index_documents(self, documents: List[Dict]):
        """Index documents using LangChain"""
        from langchain.schema import Document as LangChainDoc
        
        # Convert to LangChain documents
        langchain_docs = [
            LangChainDoc(
                page_content=doc['text'],
                metadata={
                    'url': doc.get('url', ''),
                    'title': doc.get('title', ''),
                    **doc.get('metadata', {})
                }
            )
            for doc in documents
        ]
        
        # Create vector store
        from langchain.vectorstores import Chroma
        self.vectorstore = Chroma.from_documents(
            documents=langchain_docs,
            embedding=self.embeddings,
            collection_name=self.collection_name,
            persist_directory="./chroma_db"
        )
        
        # Create BM25 retriever
        from langchain_community.retrievers import BM25Retriever
        self.bm25_retriever = BM25Retriever.from_documents(langchain_docs)
        
        # Create ensemble retriever
        from langchain.retrievers import EnsembleRetriever
        self.ensemble_retriever = EnsembleRetriever(
            retrievers=[
                self.vectorstore.as_retriever(search_kwargs={"k": 20}),
                self.bm25_retriever
            ],
            weights=[0.6, 0.4]
        )
    
    def search(self, query: str, k: int = 10) -> List[Dict]:
        """Search using ensemble retriever"""
        if not self.ensemble_retriever:
            raise ValueError("No index found. Please index documents first.")
        
        results = self.ensemble_retriever.get_relevant_documents(query)[:k]
        
        return [
            {
                'text': doc.page_content,
                'metadata': doc.metadata
            }
            for doc in results
        ]


if __name__ == "__main__":
    # Example usage
    retriever = HybridRetriever("test_collection")
    
    # Sample documents
    sample_docs = [
        {
            'id': '1',
            'text': 'Python is a high-level programming language.',
            'url': 'https://example.com/python',
            'title': 'Python Programming'
        },
        {
            'id': '2',
            'text': 'Machine learning is a subset of artificial intelligence.',
            'url': 'https://example.com/ml',
            'title': 'Machine Learning Basics'
        }
    ]
    
    # Index documents
    retriever.index_documents(sample_docs)
    
    # Search
    results = retriever.search("What is Python?", k=5)
    for result in results:
        print(f"Score: {result['combined_score']:.3f} - {result['title']}")