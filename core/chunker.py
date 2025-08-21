"""
Content Chunking Module
Splits website content into manageable chunks for indexing
"""

from typing import List, Dict, Optional
import re
from langchain.text_splitter import RecursiveCharacterTextSplitter
import hashlib


class ContentChunker:
    """Chunks website content for optimal retrieval"""
    
    def __init__(
        self,
        chunk_size: int = 512,
        overlap: int = 50,
        min_chunk_size: int = 100
    ):
        self.chunk_size = chunk_size
        self.overlap = overlap
        self.min_chunk_size = min_chunk_size
        
        # Initialize LangChain splitter as alternative
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=overlap,
            length_function=len,
            separators=["\n\n", "\n", ". ", " ", ""]
        )
    
    def chunk_content(self, content_map: Dict[str, Dict]) -> List[Dict]:
        """
        Split content into overlapping chunks
        
        Args:
            content_map: Dictionary mapping content IDs to content data
            
        Returns:
            List of chunk dictionaries
        """
        all_chunks = []
        
        for content_id, content_data in content_map.items():
            # Extract text content
            text = content_data.get('content', '')
            
            if not text or len(text) < self.min_chunk_size:
                continue
            
            # Create chunks for this page
            chunks = self._create_chunks(text, content_data)
            
            # Add metadata to each chunk
            for i, chunk_text in enumerate(chunks):
                chunk_id = hashlib.md5(
                    f"{content_id}_{i}_{chunk_text[:50]}".encode()
                ).hexdigest()
                
                chunk_data = {
                    'id': chunk_id,
                    'text': chunk_text,
                    'url': content_data.get('url', ''),
                    'title': content_data.get('title', ''),
                    'content_id': content_id,
                    'chunk_index': i,
                    'metadata': {
                        'domain': content_data.get('domain', ''),
                        'timestamp': content_data.get('timestamp', ''),
                        'word_count': len(chunk_text.split()),
                        'headings': content_data.get('headings', {})
                    }
                }
                
                all_chunks.append(chunk_data)
        
        return all_chunks
    
    def _create_chunks(self, text: str, content_data: Dict) -> List[str]:
        """Create chunks from text using different strategies"""
        
        # Strategy 1: Try to chunk by sections if headings are available
        headings = content_data.get('headings', {})
        if headings and (headings.get('h1') or headings.get('h2')):
            section_chunks = self._chunk_by_sections(text, headings)
            if section_chunks:
                return section_chunks
        
        # Strategy 2: Use sentence-based chunking
        return self._chunk_by_sentences(text)
    
    def _chunk_by_sections(self, text: str, headings: Dict) -> List[str]:
        """Chunk text based on document sections"""
        
        chunks = []
        
        # Create heading patterns
        all_headings = []
        for level in ['h1', 'h2', 'h3']:
            all_headings.extend(headings.get(level, []))
        
        if not all_headings:
            return []
        
        # Split text by headings
        sections = []
        current_section = ""
        
        lines = text.split('\n')
        for line in lines:
            # Check if line matches any heading
            is_heading = False
            for heading in all_headings:
                if heading in line:
                    if current_section:
                        sections.append(current_section)
                    current_section = line + "\n"
                    is_heading = True
                    break
            
            if not is_heading:
                current_section += line + "\n"
        
        if current_section:
            sections.append(current_section)
        
        # Now chunk each section
        for section in sections:
            if len(section) <= self.chunk_size:
                chunks.append(section.strip())
            else:
                # Section too large, split it
                section_chunks = self._chunk_by_sentences(section)
                chunks.extend(section_chunks)
        
        return chunks
    
    def _chunk_by_sentences(self, text: str) -> List[str]:
        """Chunk text by sentences with overlap"""
        
        # Split into sentences
        sentences = self._split_sentences(text)
        
        if not sentences:
            return [text] if text else []
        
        chunks = []
        current_chunk = ""
        current_length = 0
        
        for sentence in sentences:
            sentence_length = len(sentence)
            
            # Check if adding this sentence exceeds chunk size
            if current_length + sentence_length <= self.chunk_size:
                current_chunk += " " + sentence if current_chunk else sentence
                current_length += sentence_length
            else:
                # Save current chunk
                if current_chunk:
                    chunks.append(current_chunk.strip())
                
                # Start new chunk with overlap
                if self.overlap > 0 and chunks:
                    # Get last few words from previous chunk
                    overlap_text = self._get_overlap_text(current_chunk)
                    current_chunk = overlap_text + " " + sentence
                    current_length = len(current_chunk)
                else:
                    current_chunk = sentence
                    current_length = sentence_length
        
        # Add final chunk
        if current_chunk and len(current_chunk) >= self.min_chunk_size:
            chunks.append(current_chunk.strip())
        
        return chunks
    
    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences"""
        
        # Improved sentence splitting
        # Handle common abbreviations
        text = re.sub(r'\b(Mr|Mrs|Dr|Ms|Prof|Sr|Jr)\.\s*', r'\1<DOT> ', text)
        text = re.sub(r'\b(Inc|Ltd|Corp|Co)\.\s*', r'\1<DOT> ', text)
        text = re.sub(r'\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.\s*', r'\1<DOT> ', text)
        
        # Split by sentence endings
        sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
        
        # Restore dots
        sentences = [s.replace('<DOT>', '.') for s in sentences]
        
        # Filter out empty sentences
        sentences = [s.strip() for s in sentences if s.strip()]
        
        return sentences
    
    def _get_overlap_text(self, chunk: str) -> str:
        """Get overlap text from the end of a chunk"""
        
        words = chunk.split()
        overlap_words = words[-self.overlap:] if len(words) > self.overlap else words
        return " ".join(overlap_words)
    
    def chunk_with_langchain(self, content_map: Dict[str, Dict]) -> List[Dict]:
        """Alternative chunking using LangChain splitter"""
        
        all_chunks = []
        
        for content_id, content_data in content_map.items():
            text = content_data.get('content', '')
            
            if not text:
                continue
            
            # Use LangChain splitter
            chunk_texts = self.text_splitter.split_text(text)
            
            for i, chunk_text in enumerate(chunk_texts):
                chunk_id = hashlib.md5(
                    f"{content_id}_{i}_{chunk_text[:50]}".encode()
                ).hexdigest()
                
                chunk_data = {
                    'id': chunk_id,
                    'text': chunk_text,
                    'url': content_data.get('url', ''),
                    'title': content_data.get('title', ''),
                    'content_id': content_id,
                    'chunk_index': i,
                    'metadata': {
                        'domain': content_data.get('domain', ''),
                        'timestamp': content_data.get('timestamp', ''),
                        'word_count': len(chunk_text.split())
                    }
                }
                
                all_chunks.append(chunk_data)
        
        return all_chunks


class SemanticChunker:
    """Advanced chunker that considers semantic boundaries"""
    
    def __init__(self, chunk_size: int = 512):
        self.chunk_size = chunk_size
        
    def chunk_by_semantic_similarity(self, text: str) -> List[str]:
        """Chunk text based on semantic similarity between sentences"""
        
        # This would require sentence embeddings to find semantic boundaries
        # For now, return simple implementation
        chunker = ContentChunker(chunk_size=self.chunk_size)
        return chunker._chunk_by_sentences(text)


if __name__ == "__main__":
    # Example usage
    chunker = ContentChunker(chunk_size=512, overlap=50)
    
    sample_content = {
        'page1': {
            'content': """Python is a high-level programming language. 
            It is known for its simplicity and readability. 
            Python supports multiple programming paradigms including procedural, 
            object-oriented, and functional programming. 
            It has a large standard library and active community.""",
            'url': 'https://example.com/python',
            'title': 'Python Programming'
        }
    }
    
    chunks = chunker.chunk_content(sample_content)
    
    for chunk in chunks:
        print(f"Chunk {chunk['chunk_index']}: {chunk['text'][:100]}...")
        print(f"  Words: {chunk['metadata']['word_count']}")
        print()