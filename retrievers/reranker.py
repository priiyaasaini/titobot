"""
Reranking Module
Cross-encoder based reranking for improving retrieval relevance
"""

import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification
from typing import List, Dict, Tuple
import numpy as np
from sentence_transformers import CrossEncoder
import cohere
from dataclasses import dataclass


@dataclass
class RerankResult:
    """Result structure after reranking"""
    text: str
    url: str
    title: str
    metadata: Dict
    original_score: float
    rerank_score: float
    final_score: float


class CrossEncoderReranker:
    """Cross-encoder based reranker for improved relevance"""
    
    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        device: str = None
    ):
        self.model_name = model_name
        self.device = device or ('cuda' if torch.cuda.is_available() else 'cpu')
        
        print(f"Loading cross-encoder model: {model_name}")
        self.model = CrossEncoder(model_name, device=self.device)
        
    def rerank(
        self,
        query: str,
        documents: List[Dict],
        top_k: int = 5,
        return_scores: bool = True
    ) -> List[RerankResult]:
        """Rerank documents based on query relevance"""
        
        if not documents:
            return []
        
        # Prepare pairs for reranking
        pairs = [(query, doc.get('text', '')) for doc in documents]
        
        # Get reranking scores
        print(f"Reranking {len(documents)} documents...")
        scores = self.model.predict(pairs)
        
        # Combine with original scores
        reranked_results = []
        for i, (doc, rerank_score) in enumerate(zip(documents, scores)):
            original_score = doc.get('combined_score', 0)
            
            # Calculate final score (weighted combination)
            final_score = (original_score * 0.3) + (float(rerank_score) * 0.7)
            
            result = RerankResult(
                text=doc.get('text', ''),
                url=doc.get('url', ''),
                title=doc.get('title', ''),
                metadata=doc.get('metadata', {}),
                original_score=original_score,
                rerank_score=float(rerank_score),
                final_score=final_score
            )
            reranked_results.append(result)
        
        # Sort by final score
        reranked_results.sort(key=lambda x: x.final_score, reverse=True)
        
        # Return top k
        return reranked_results[:top_k]


class TransformerReranker:
    """Alternative reranker using transformers directly"""
    
    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    ):
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        
        print(f"Loading transformer model: {model_name}")
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        self.model = AutoModelForSequenceClassification.from_pretrained(model_name)
        self.model.to(self.device)
        self.model.eval()
    
    def rerank(
        self,
        query: str,
        documents: List[Dict],
        top_k: int = 5,
        batch_size: int = 32
    ) -> List[RerankResult]:
        """Rerank documents using transformer model"""
        
        if not documents:
            return []
        
        all_scores = []
        
        # Process in batches for efficiency
        for i in range(0, len(documents), batch_size):
            batch_docs = documents[i:i + batch_size]
            batch_pairs = [(query, doc.get('text', '')) for doc in batch_docs]
            
            # Tokenize
            inputs = self.tokenizer(
                batch_pairs,
                padding=True,
                truncation=True,
                max_length=512,
                return_tensors='pt'
            ).to(self.device)
            
            # Get scores
            with torch.no_grad():
                outputs = self.model(**inputs)
                scores = torch.sigmoid(outputs.logits).squeeze(-1)
                all_scores.extend(scores.cpu().numpy())
        
        # Create reranked results
        reranked_results = []
        for doc, rerank_score in zip(documents, all_scores):
            original_score = doc.get('combined_score', 0)
            final_score = (original_score * 0.3) + (float(rerank_score) * 0.7)
            
            result = RerankResult(
                text=doc.get('text', ''),
                url=doc.get('url', ''),
                title=doc.get('title', ''),
                metadata=doc.get('metadata', {}),
                original_score=original_score,
                rerank_score=float(rerank_score),
                final_score=final_score
            )
            reranked_results.append(result)
        
        # Sort and return top k
        reranked_results.sort(key=lambda x: x.final_score, reverse=True)
        return reranked_results[:top_k]


class CohereReranker:
    """Reranker using Cohere's rerank API"""
    
    def __init__(self, api_key: str = None):
        if api_key:
            self.co = cohere.Client(api_key)
        else:
            # Use environment variable
            import os
            api_key = os.getenv('COHERE_API_KEY')
            if not api_key:
                raise ValueError("Cohere API key not provided")
            self.co = cohere.Client(api_key)
    
    def rerank(
        self,
        query: str,
        documents: List[Dict],
        top_k: int = 5,
        model: str = 'rerank-english-v2.0'
    ) -> List[RerankResult]:
        """Rerank using Cohere API"""
        
        if not documents:
            return []
        
        # Prepare documents for Cohere
        doc_texts = [doc.get('text', '') for doc in documents]
        
        # Call Cohere rerank
        try:
            response = self.co.rerank(
                query=query,
                documents=doc_texts,
                top_n=top_k,
                model=model
            )
            
            # Process results
            reranked_results = []
            for result in response:
                idx = result.index
                doc = documents[idx]
                
                result_obj = RerankResult(
                    text=doc.get('text', ''),
                    url=doc.get('url', ''),
                    title=doc.get('title', ''),
                    metadata=doc.get('metadata', {}),
                    original_score=doc.get('combined_score', 0),
                    rerank_score=result.relevance_score,
                    final_score=result.relevance_score
                )
                reranked_results.append(result_obj)
            
            return reranked_results
            
        except Exception as e:
            print(f"Cohere reranking failed: {e}")
            # Fallback to original order
            return [
                RerankResult(
                    text=doc.get('text', ''),
                    url=doc.get('url', ''),
                    title=doc.get('title', ''),
                    metadata=doc.get('metadata', {}),
                    original_score=doc.get('combined_score', 0),
                    rerank_score=0,
                    final_score=doc.get('combined_score', 0)
                )
                for doc in documents[:top_k]
            ]


class EnsembleReranker:
    """Ensemble multiple rerankers for better performance"""
    
    def __init__(self, rerankers: List = None):
        if rerankers is None:
            # Default ensemble
            self.rerankers = [
                CrossEncoderReranker(),
            ]
        else:
            self.rerankers = rerankers
    
    def rerank(
        self,
        query: str,
        documents: List[Dict],
        top_k: int = 5
    ) -> List[RerankResult]:
        """Ensemble reranking"""
        
        if not documents:
            return []
        
        # Get scores from all rerankers
        all_scores = []
        for reranker in self.rerankers:
            results = reranker.rerank(query, documents, top_k=len(documents))
            
            # Create score map
            score_map = {
                result.text: result.rerank_score
                for result in results
            }
            all_scores.append(score_map)
        
        # Average scores
        final_results = []
        for doc in documents:
            text = doc.get('text', '')
            
            # Get average rerank score
            scores = [
                score_map.get(text, 0)
                for score_map in all_scores
            ]
            avg_rerank_score = np.mean(scores) if scores else 0
            
            # Calculate final score
            original_score = doc.get('combined_score', 0)
            final_score = (original_score * 0.3) + (avg_rerank_score * 0.7)
            
            result = RerankResult(
                text=text,
                url=doc.get('url', ''),
                title=doc.get('title', ''),
                metadata=doc.get('metadata', {}),
                original_score=original_score,
                rerank_score=avg_rerank_score,
                final_score=final_score
            )
            final_results.append(result)
        
        # Sort and return top k
        final_results.sort(key=lambda x: x.final_score, reverse=True)
        return final_results[:top_k]


if __name__ == "__main__":
    # Example usage
    reranker = CrossEncoderReranker()
    
    # Sample documents
    documents = [
        {
            'text': 'Python is a programming language that lets you work quickly.',
            'title': 'Python Programming',
            'url': 'https://python.org',
            'combined_score': 0.8
        },
        {
            'text': 'Java is a high-level, class-based, object-oriented programming language.',
            'title': 'Java Programming',
            'url': 'https://java.com',
            'combined_score': 0.6
        }
    ]
    
    # Rerank
    query = "What is Python?"
    results = reranker.rerank(query, documents, top_k=2)
    
    for result in results:
        print(f"Score: {result.final_score:.3f} - {result.title}")
        print(f"  Original: {result.original_score:.3f}, Rerank: {result.rerank_score:.3f}")