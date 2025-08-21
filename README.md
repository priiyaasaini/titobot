# TitoBot - AI Website Assistant with Hybrid Retrieval

TitoBot is an intelligent chatbot that crawls websites, indexes their content using hybrid retrieval (semantic + keyword search), and answers user queries using Claude AI with reranking for optimal relevance.

## Features

✅ **Web Scraping**: Automated website crawling with robots.txt compliance  
✅ **Hybrid Retrieval**: Combines semantic (vector) and keyword (BM25) search  
✅ **Reranking**: Cross-encoder models for relevance optimization  
✅ **Claude AI Integration**: Natural language responses with citations  
✅ **Incremental Indexing**: Efficient updates for changed content  
✅ **Web Interface**: Clean, modern chat UI  
✅ **REST API**: Easy integration with any application  

## Architecture

```
User Query
    ↓
Web Scraping → Chunking → Hybrid Indexing
                              ↓
                    [ChromaDB + BM25]
                              ↓
                      Retrieval (Top-K)
                              ↓
                      Reranking (Cross-Encoder)
                              ↓
                      Claude AI (RAG)
                              ↓
                      Response with Sources
```

## Quick Start

### 1. Installation

```bash
# Clone the repository
cd code/python/titobot

# Install dependencies
pip install -r requirements.txt
```

### 2. Configuration

The Claude API key is already configured in the code. To use your own key, update it in `core/claude_client.py`:

```python
api_key="your-claude-api-key-here"
```

### 3. Run the Server

```bash
# Start the API server
python api/server.py

# Server will run on http://localhost:8080
```

### 4. Access the Web Interface

Open your browser and navigate to:
```
http://localhost:8080/index.html
```

## Usage

### Web Interface

1. Enter a website domain (e.g., `example.com`)
2. Click "Initialize Bot" to crawl and index the site
3. Start asking questions about the website content
4. View answers with source citations

### API Usage

#### Initialize a Domain
```bash
curl -X POST http://localhost:8080/api/initialize \
  -H "Content-Type: application/json" \
  -d '{"domain": "example.com"}'
```

#### Chat with Bot
```bash
curl -X POST http://localhost:8080/api/chat \
  -H "Content-Type: application/json" \
  -d '{
    "domain": "example.com",
    "query": "What is this website about?",
    "include_sources": true
  }'
```

#### Get Bot Status
```bash
curl http://localhost:8080/api/status/example.com
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/initialize` | Initialize bot for a domain |
| POST | `/api/chat` | Send chat message |
| GET | `/api/status/{domain}` | Get bot status |
| GET | `/api/history/{domain}` | Get conversation history |
| POST | `/api/clear-history` | Clear conversation history |
| GET | `/api/bots` | List all active bots |
| GET | `/api/health` | Health check |

## Project Structure

```
titobot/
├── scrapers/
│   └── website_scraper.py      # Web crawling and content extraction
├── retrievers/
│   ├── hybrid_retriever.py     # Hybrid search implementation
│   └── reranker.py             # Cross-encoder reranking
├── core/
│   ├── chatbot.py              # Main chatbot orchestrator
│   ├── claude_client.py        # Claude AI integration
│   └── chunker.py              # Content chunking strategies
├── api/
│   └── server.py               # REST API server
├── frontend/
│   └── index.html              # Web interface
└── requirements.txt            # Python dependencies
```

## Configuration Options

Create a `config.json` file to customize settings:

```json
{
  "max_pages": 500,
  "chunk_size": 512,
  "chunk_overlap": 50,
  "embedding_model": "all-MiniLM-L6-v2",
  "reranker_model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
  "llm_model": "claude-3-sonnet-20240229",
  "semantic_weight": 0.6,
  "keyword_weight": 0.4,
  "top_k_retrieval": 20,
  "top_k_rerank": 5
}
```

## How It Works

### 1. Web Scraping
- Crawls website respecting robots.txt
- Extracts text, metadata, and structured data
- Handles incremental updates efficiently

### 2. Hybrid Retrieval
- **Semantic Search**: Uses sentence transformers to create embeddings stored in ChromaDB
- **Keyword Search**: Implements BM25 ranking for exact term matching
- **Fusion**: Combines both scores with configurable weights

### 3. Reranking
- Uses cross-encoder models (ms-marco-MiniLM)
- Re-scores retrieved chunks based on query relevance
- Significantly improves answer quality

### 4. Response Generation
- Sends top-ranked chunks to Claude AI
- Generates contextual responses with citations
- Maintains conversation history

## Advanced Features

### Incremental Crawling
The scraper caches previously crawled content and only updates changed pages:

```python
scraper = IncrementalScraper("example.com")
result = await scraper.crawl()
# Returns: new_pages, updated_pages
```

### Custom Rerankers
Support for multiple reranking strategies:
- Cross-encoder (default)
- Cohere Reranker API
- Ensemble reranking

### Streaming Responses
Enable real-time streaming for better UX:

```python
async for chunk in bot.chat(query, stream=True):
    print(chunk, end='')
```

## Performance Tips

1. **For Large Sites**: Use FAISS instead of ChromaDB for >10,000 chunks
2. **Batch Processing**: Index multiple documents at once
3. **Caching**: Enable result caching for frequent queries
4. **GPU Acceleration**: Use CUDA for transformer models if available

## Troubleshooting

### Common Issues

1. **Import Errors**: Ensure all dependencies are installed
   ```bash
   pip install -r requirements.txt
   ```

2. **ChromaDB Issues**: Clear the database
   ```bash
   rm -rf chroma_db/
   ```

3. **Memory Issues**: Reduce chunk size or max_pages in config

4. **Slow Crawling**: Adjust crawl delay and max_depth

## Development

### Running Tests
```bash
python -m pytest tests/
```

### Adding New Features
1. Extend base classes in respective modules
2. Update API endpoints in `server.py`
3. Modify frontend as needed

## License

MIT License - Feel free to use and modify

## Contributing

Contributions welcome! Please submit PRs with:
- Clear descriptions
- Test coverage
- Documentation updates

## Support

For issues or questions:
- Open an issue on GitHub
- Check documentation in code comments
- Review example usage in main blocks

---

Built with ❤️ using Claude AI, ChromaDB, and modern NLP techniques