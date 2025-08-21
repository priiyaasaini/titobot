"""
Storage Report for TitoBot
Shows detailed information about indexed content
"""

import chromadb
from chromadb.config import Settings
import os
from datetime import datetime

def generate_storage_report():
    # Connect to ChromaDB
    client = chromadb.PersistentClient(
        path="./chroma_db",
        settings=Settings(anonymized_telemetry=False)
    )
    
    collections = client.list_collections()
    
    print("\n" + "="*70)
    print(" TITOBOT STORAGE MEMORY REPORT")
    print(" Generated:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("="*70)
    
    if not collections:
        print("\n[!] No data in storage. Please initialize a domain first.")
        return
    
    print(f"\n[+] Total Collections: {len(collections)}")
    print()
    
    total_chunks = 0
    
    for i, collection in enumerate(collections, 1):
        # Extract domain from collection name
        domain = collection.name.replace("titobot_", "").replace("_", ".")
        
        print(f"{i}. Domain: {domain}")
        print("   " + "-"*40)
        
        count = collection.count()
        total_chunks += count
        
        print(f"   Chunks Indexed: {count}")
        
        # Get sample data for analysis
        if count > 0:
            sample = collection.get(limit=20)
            
            # Analyze content
            urls = set()
            titles = set()
            
            if sample.get('metadatas'):
                for metadata in sample['metadatas']:
                    if metadata:
                        if 'url' in metadata:
                            urls.add(metadata['url'])
                        if 'title' in metadata:
                            title = metadata['title']
                            # Clean title for safe printing
                            title = ''.join(char for char in title if ord(char) < 128)
                            if title:
                                titles.add(title)
            
            print(f"   Unique Pages Sampled: {len(urls)}")
            
            print("\n   Sample Content Topics:")
            for j, title in enumerate(list(titles)[:8], 1):
                print(f"     {j}. {title[:50]}")
            
            # Calculate average chunk size
            if sample.get('documents'):
                avg_size = sum(len(doc) for doc in sample['documents']) / len(sample['documents'])
                print(f"\n   Average Chunk Size: {avg_size:.0f} characters")
        
        print()
    
    # Storage statistics
    print("="*70)
    print(" STORAGE STATISTICS")
    print("="*70)
    
    # Calculate storage size
    total_size = 0
    file_count = 0
    
    if os.path.exists("./chroma_db"):
        for root, dirs, files in os.walk("./chroma_db"):
            for file in files:
                filepath = os.path.join(root, file)
                total_size += os.path.getsize(filepath)
                file_count += 1
    
    print(f"\n Total Chunks Across All Domains: {total_chunks}")
    print(f" Total Files in Storage: {file_count}")
    print(f" Total Storage Size: {total_size / (1024*1024):.2f} MB")
    
    # Estimate capacity
    avg_chunks_per_domain = total_chunks / len(collections) if collections else 0
    print(f" Average Chunks per Domain: {avg_chunks_per_domain:.0f}")
    
    print("\n" + "="*70)
    print(" INDEXED DOMAINS")
    print("="*70)
    
    for collection in collections:
        domain = collection.name.replace("titobot_", "").replace("_", ".")
        status = "Active" if collection.count() > 0 else "Empty"
        print(f"\n  [{status}] {domain}")
        print(f"         Collection ID: {collection.name}")
        print(f"         Documents: {collection.count()}")
    
    print("\n" + "="*70)
    print(" HOW TO USE THIS DATA")
    print("="*70)
    print("\n 1. Each domain has its content split into chunks")
    print(" 2. Chunks are embedded and stored as vectors")
    print(" 3. When you ask a question, relevant chunks are retrieved")
    print(" 4. These chunks provide context for AI to generate answers")
    print("\n To query a domain:")
    print("   - Make sure the domain is initialized")
    print("   - Ask questions about that domain's content")
    print("   - The bot will search and provide relevant answers")
    
    print("\n" + "="*70)
    print()

if __name__ == "__main__":
    try:
        generate_storage_report()
    except Exception as e:
        print(f"Error generating report: {e}")