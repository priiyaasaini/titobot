"""
Inspect TitoBot Storage
Shows what's currently stored in ChromaDB
"""

import chromadb
from chromadb.config import Settings
import json

def inspect_storage():
    # Connect to ChromaDB
    client = chromadb.PersistentClient(
        path="./chroma_db",
        settings=Settings(anonymized_telemetry=False)
    )
    
    # List all collections
    collections = client.list_collections()
    
    print("=" * 60)
    print("TITOBOT STORAGE INSPECTION")
    print("=" * 60)
    
    if not collections:
        print("No collections found in storage.")
        return
    
    print(f"\nFound {len(collections)} collection(s) in storage:\n")
    
    for collection in collections:
        print(f"Collection: {collection.name}")
        print("-" * 40)
        
        # Get collection details
        count = collection.count()
        print(f"  Total chunks stored: {count}")
        
        if count > 0:
            # Get sample data
            sample = collection.get(limit=5)
            
            # Extract unique URLs
            if sample.get('metadatas'):
                urls = set()
                titles = set()
                for metadata in sample['metadatas']:
                    if metadata:
                        if 'url' in metadata:
                            urls.add(metadata['url'])
                        if 'title' in metadata:
                            titles.add(metadata['title'])
                
                print(f"  Sample URLs indexed:")
                for url in list(urls)[:5]:
                    print(f"    - {url}")
                
                print(f"  Sample page titles:")
                for title in list(titles)[:5]:
                    print(f"    - {title}")
            
            # Show sample content
            if sample.get('documents'):
                print(f"\n  Sample content (first chunk):")
                first_doc = sample['documents'][0]
                preview = first_doc[:200] + "..." if len(first_doc) > 200 else first_doc
                print(f"    {preview}")
        
        print()
    
    # Check total storage size
    import os
    
    total_size = 0
    for root, dirs, files in os.walk("./chroma_db"):
        for file in files:
            filepath = os.path.join(root, file)
            total_size += os.path.getsize(filepath)
    
    print(f"\nTotal storage size: {total_size / (1024*1024):.2f} MB")
    
    # Show collection metadata
    print("\n" + "=" * 60)
    print("DETAILED COLLECTION INFO")
    print("=" * 60)
    
    for collection in collections:
        print(f"\nCollection: {collection.name}")
        
        # Get all data (limited to prevent overload)
        data = collection.get(limit=10)
        
        if data.get('metadatas'):
            # Count unique domains
            domains = set()
            for metadata in data['metadatas']:
                if metadata and 'domain' in metadata:
                    domains.add(metadata['domain'])
            
            if domains:
                print(f"  Domains indexed: {', '.join(domains)}")
        
        # Show statistics
        print(f"  Collection ID: {collection.id}")
        print(f"  Total documents: {collection.count()}")
        
        # Peek at metadata structure
        if data.get('metadatas') and data['metadatas'][0]:
            print(f"  Metadata fields: {list(data['metadatas'][0].keys())}")

if __name__ == "__main__":
    inspect_storage()