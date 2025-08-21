"""
Enhanced Web Scraper for TitoBot
Crawls websites and extracts content for conversational AI
"""

import asyncio
import aiohttp
import logging
from typing import List, Dict, Set, Optional, Tuple
from urllib.parse import urljoin, urlparse, urlunparse
from bs4 import BeautifulSoup
import hashlib
import json
import time
from datetime import datetime
import re
from tenacity import retry, stop_after_attempt, wait_exponential
try:
    import validators
except ImportError:
    validators = None

logger = logging.getLogger(__name__)


class WebScraper:
    """Advanced web scraper with content extraction and processing"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.max_depth = config.get('scraping', {}).get('max_depth', 3)
        self.max_pages = config.get('scraping', {}).get('max_pages', 500)
        self.timeout = config.get('scraping', {}).get('timeout', 30)
        self.user_agent = config.get('scraping', {}).get('user_agent', 'TitoBot/1.0')
        self.concurrent_requests = config.get('scraping', {}).get('concurrent_requests', 5)
        
        self.visited_urls: Set[str] = set()
        self.scraped_content: List[Dict] = []
        self.domain_restriction = True
        
    def normalize_url(self, url: str) -> str:
        """Normalize URL for consistent comparison"""
        parsed = urlparse(url.lower())
        # Remove fragment and trailing slash
        normalized = urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path.rstrip('/'),
            parsed.params,
            parsed.query,
            ''
        ))
        return normalized
    
    def is_valid_url(self, url: str, base_domain: str) -> bool:
        """Check if URL is valid and within domain"""
        # Simple URL validation if validators not available
        if validators:
            if not validators.url(url):
                return False
        else:
            # Basic URL validation
            if not url.startswith(('http://', 'https://')):
                return False
            
        parsed_url = urlparse(url)
        parsed_base = urlparse(base_domain)
        
        # Check domain restriction
        if self.domain_restriction and parsed_url.netloc != parsed_base.netloc:
            return False
            
        # Skip non-HTML content
        skip_extensions = {'.pdf', '.jpg', '.jpeg', '.png', '.gif', '.zip', '.exe', '.mp4', '.mp3'}
        path_lower = parsed_url.path.lower()
        if any(path_lower.endswith(ext) for ext in skip_extensions):
            return False
            
        return True
    
    async def fetch_page(self, session: aiohttp.ClientSession, url: str) -> Optional[Tuple[str, str]]:
        """Fetch a single page with retry logic"""
        headers = {'User-Agent': self.user_agent}
        
        try:
            async with session.get(url, headers=headers, timeout=self.timeout) as response:
                if response.status == 200:
                    content_type = response.headers.get('Content-Type', '')
                    if 'text/html' in content_type:
                        html = await response.text()
                        return html, str(response.url)
                else:
                    logger.warning(f"Failed to fetch {url}: Status {response.status}")
        except asyncio.TimeoutError:
            logger.error(f"Timeout fetching {url}")
        except Exception as e:
            logger.error(f"Error fetching {url}: {str(e)}")
        
        return None
    
    def extract_content(self, html: str, url: str) -> Dict:
        """Extract structured content from HTML"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Remove script and style elements
        for element in soup(['script', 'style', 'noscript']):
            element.decompose()
        
        # Extract metadata
        title = soup.find('title')
        title_text = title.get_text(strip=True) if title else ''
        
        meta_description = soup.find('meta', attrs={'name': 'description'})
        description = meta_description.get('content', '') if meta_description else ''
        
        # Extract headings
        headings = {
            'h1': [h.get_text(strip=True) for h in soup.find_all('h1')],
            'h2': [h.get_text(strip=True) for h in soup.find_all('h2')],
            'h3': [h.get_text(strip=True) for h in soup.find_all('h3')]
        }
        
        # Extract main content
        main_content = ''
        content_areas = soup.find_all(['main', 'article', 'section', 'div'], 
                                     class_=re.compile('content|main|body|article'))
        
        if content_areas:
            for area in content_areas[:3]:  # Limit to first 3 content areas
                main_content += ' ' + area.get_text(separator=' ', strip=True)
        else:
            # Fallback to body content
            body = soup.find('body')
            if body:
                main_content = body.get_text(separator=' ', strip=True)
        
        # Clean content
        main_content = re.sub(r'\s+', ' ', main_content).strip()
        
        # Extract links for further crawling
        links = []
        for link in soup.find_all('a', href=True):
            href = link['href']
            absolute_url = urljoin(url, href)
            links.append(absolute_url)
        
        # Extract structured data (JSON-LD, microdata)
        structured_data = []
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string)
                structured_data.append(data)
            except json.JSONDecodeError:
                pass
        
        # Generate content hash for deduplication
        content_hash = hashlib.md5(main_content.encode()).hexdigest()
        
        return {
            'url': url,
            'title': title_text,
            'description': description,
            'headings': headings,
            'content': main_content[:5000],  # Limit content length
            'links': links,
            'structured_data': structured_data,
            'content_hash': content_hash,
            'scraped_at': datetime.now().isoformat(),
            'word_count': len(main_content.split())
        }
    
    async def crawl_website(self, start_url: str) -> List[Dict]:
        """Crawl website starting from given URL"""
        logger.info(f"Starting crawl from: {start_url}")
        
        # Normalize and validate start URL
        start_url = self.normalize_url(start_url)
        if validators:
            if not validators.url(start_url):
                raise ValueError(f"Invalid URL: {start_url}")
        else:
            # Basic validation
            if not start_url.startswith(('http://', 'https://')):
                raise ValueError(f"Invalid URL: {start_url}")
        
        # Parse domain for restriction
        parsed_start = urlparse(start_url)
        base_domain = f"{parsed_start.scheme}://{parsed_start.netloc}"
        
        # Initialize crawl queue
        to_crawl = [(start_url, 0)]  # (url, depth)
        seen_content = set()
        
        connector = aiohttp.TCPConnector(limit=self.concurrent_requests)
        async with aiohttp.ClientSession(connector=connector) as session:
            while to_crawl and len(self.scraped_content) < self.max_pages:
                # Process batch of URLs
                batch = []
                for _ in range(min(self.concurrent_requests, len(to_crawl))):
                    if to_crawl:
                        url, depth = to_crawl.pop(0)
                        
                        # Skip if already visited or too deep
                        normalized_url = self.normalize_url(url)
                        if normalized_url in self.visited_urls or depth > self.max_depth:
                            continue
                        
                        self.visited_urls.add(normalized_url)
                        batch.append((url, depth))
                
                # Fetch pages concurrently
                tasks = [self.fetch_page(session, url) for url, _ in batch]
                results = await asyncio.gather(*tasks)
                
                # Process results
                for (url, depth), result in zip(batch, results):
                    if result:
                        html, final_url = result
                        content_data = self.extract_content(html, final_url)
                        
                        # Check for duplicate content
                        if content_data['content_hash'] not in seen_content:
                            seen_content.add(content_data['content_hash'])
                            content_data['depth'] = depth
                            self.scraped_content.append(content_data)
                            
                            logger.info(f"Scraped: {final_url} (depth: {depth}, pages: {len(self.scraped_content)})")
                            
                            # Add new links to crawl queue
                            if depth < self.max_depth:
                                for link in content_data['links']:
                                    if self.is_valid_url(link, base_domain):
                                        normalized_link = self.normalize_url(link)
                                        if normalized_link not in self.visited_urls:
                                            to_crawl.append((link, depth + 1))
                
                # Rate limiting
                await asyncio.sleep(0.5)
        
        logger.info(f"Crawl complete. Scraped {len(self.scraped_content)} pages")
        return self.scraped_content
    
    def save_results(self, output_file: str):
        """Save scraped content to file"""
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(self.scraped_content, f, indent=2, ensure_ascii=False)
        logger.info(f"Saved results to {output_file}")


async def scrape_website(url: str, config: Dict) -> List[Dict]:
    """Main function to scrape a website"""
    scraper = WebScraper(config)
    content = await scraper.crawl_website(url)
    return content