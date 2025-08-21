"""
Website Scraper Module
Crawls and extracts content from websites for indexing
"""

import asyncio
import aiohttp
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin, urldefrag
import hashlib
from typing import List, Dict, Set, Optional
import json
from datetime import datetime
import time
from urllib.robotparser import RobotFileParser


class WebsiteScraper:
    """Advanced web scraper with async crawling and content extraction"""
    
    def __init__(self, domain: str, max_pages: int = 500, max_depth: int = 5):
        self.domain = domain.strip('/')
        self.base_url = f"https://{domain}" if not domain.startswith("http") else domain
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.visited_urls: Set[str] = set()
        self.content_map: Dict[str, Dict] = {}
        self.robots_parser = None
        
    async def crawl(self) -> Dict[str, Dict]:
        """Main crawl method that orchestrates the scraping process"""
        print(f"Starting crawl of {self.domain}...")
        
        # Check robots.txt
        await self._parse_robots_txt()
        
        # Start crawling
        async with aiohttp.ClientSession() as session:
            await self._crawl_recursive(self.base_url, session, depth=0)
            
        print(f"Crawl complete. Scraped {len(self.content_map)} pages")
        return self.content_map
    
    async def _parse_robots_txt(self):
        """Parse robots.txt to respect crawling rules"""
        robots_url = urljoin(self.base_url, '/robots.txt')
        try:
            self.robots_parser = RobotFileParser()
            self.robots_parser.set_url(robots_url)
            
            # Fetch and parse robots.txt
            async with aiohttp.ClientSession() as session:
                async with session.get(robots_url, timeout=5) as response:
                    if response.status == 200:
                        robots_content = await response.text()
                        # Parse the content
                        self.robots_parser.parse(robots_content.splitlines())
        except:
            print(f"Could not fetch robots.txt for {self.domain}")
            self.robots_parser = None
    
    def _can_fetch(self, url: str) -> bool:
        """Check if URL can be fetched according to robots.txt"""
        if not self.robots_parser:
            return True
        return self.robots_parser.can_fetch('TitoBot/1.0', url)
    
    async def _crawl_recursive(self, url: str, session: aiohttp.ClientSession, depth: int):
        """Recursively crawl website pages"""
        # Stop conditions
        if (len(self.visited_urls) >= self.max_pages or 
            depth > self.max_depth or 
            url in self.visited_urls):
            return
        
        # Check robots.txt
        if not self._can_fetch(url):
            return
            
        # Clean URL (remove fragment)
        url, _ = urldefrag(url)
        self.visited_urls.add(url)
        
        try:
            # Add delay to be respectful
            await asyncio.sleep(0.5)
            
            async with session.get(url, timeout=10, headers={
                'User-Agent': 'TitoBot/1.0 (Compatible; Web Crawler for AI Assistant)'
            }) as response:
                if response.status == 200:
                    html = await response.text()
                    
                    # Extract and store content
                    content = await self._extract_content(html, url)
                    content_id = hashlib.md5(url.encode()).hexdigest()
                    self.content_map[content_id] = content
                    
                    # Find and crawl internal links
                    if depth < self.max_depth:
                        soup = BeautifulSoup(html, 'html.parser')
                        tasks = []
                        
                        for link in soup.find_all('a', href=True):
                            next_url = urljoin(url, link['href'])
                            
                            if self._is_same_domain(next_url) and next_url not in self.visited_urls:
                                tasks.append(
                                    self._crawl_recursive(next_url, session, depth + 1)
                                )
                        
                        # Limit concurrent requests
                        if tasks:
                            await asyncio.gather(*tasks[:5], return_exceptions=True)
                            
        except Exception as e:
            print(f"Error crawling {url}: {str(e)[:100]}")
    
    async def _extract_content(self, html: str, url: str) -> Dict:
        """Extract structured content from HTML page"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Remove unwanted elements
        for element in soup(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            element.decompose()
        
        # Extract metadata
        title = soup.find('title')
        title_text = title.text.strip() if title else ''
        
        meta_desc = ''
        meta_tag = soup.find('meta', attrs={'name': 'description'})
        if meta_tag and meta_tag.get('content'):
            meta_desc = meta_tag['content']
        
        # Extract headings
        headings = {
            'h1': [h.text.strip() for h in soup.find_all('h1')],
            'h2': [h.text.strip() for h in soup.find_all('h2')],
            'h3': [h.text.strip() for h in soup.find_all('h3')]
        }
        
        # Extract main content
        # Try to find main content area
        main_content = soup.find('main') or soup.find('article') or soup.find('div', class_='content')
        if main_content:
            text_content = main_content.get_text(separator=' ', strip=True)
        else:
            text_content = soup.get_text(separator=' ', strip=True)
        
        # Clean text
        text_content = ' '.join(text_content.split())
        
        # Extract structured data (JSON-LD)
        structured_data = []
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string)
                structured_data.append(data)
            except:
                pass
        
        return {
            'url': url,
            'title': title_text,
            'meta_description': meta_desc,
            'headings': headings,
            'content': text_content[:10000],  # Limit content length
            'structured_data': structured_data,
            'timestamp': datetime.now().isoformat(),
            'domain': self.domain,
            'word_count': len(text_content.split())
        }
    
    def _is_same_domain(self, url: str) -> bool:
        """Check if URL belongs to the same domain"""
        try:
            parsed = urlparse(url)
            base_parsed = urlparse(self.base_url)
            return parsed.netloc == base_parsed.netloc
        except:
            return False


class IncrementalScraper(WebsiteScraper):
    """Scraper with incremental crawling capabilities"""
    
    def __init__(self, domain: str, cache_file: str = None, **kwargs):
        super().__init__(domain, **kwargs)
        self.cache_file = cache_file or f"cache_{domain.replace('.', '_')}.json"
        self.previous_content = self._load_cache()
    
    def _load_cache(self) -> Dict:
        """Load previously scraped content from cache"""
        try:
            with open(self.cache_file, 'r') as f:
                return json.load(f)
        except:
            return {}
    
    def _save_cache(self):
        """Save scraped content to cache"""
        with open(self.cache_file, 'w') as f:
            json.dump(self.content_map, f, indent=2)
    
    async def crawl(self) -> Dict[str, Dict]:
        """Crawl with incremental updates"""
        result = await super().crawl()
        
        # Identify changes
        new_pages = set(result.keys()) - set(self.previous_content.keys())
        updated_pages = []
        
        for page_id, content in result.items():
            if page_id in self.previous_content:
                # Check if content has changed
                old_content = self.previous_content[page_id].get('content', '')
                if content.get('content', '') != old_content:
                    updated_pages.append(page_id)
        
        print(f"New pages: {len(new_pages)}, Updated pages: {len(updated_pages)}")
        
        # Save cache
        self._save_cache()
        
        return {
            'all_content': result,
            'new_pages': list(new_pages),
            'updated_pages': updated_pages
        }


if __name__ == "__main__":
    # Example usage
    async def test_scraper():
        scraper = WebsiteScraper("example.com", max_pages=10, max_depth=2)
        content = await scraper.crawl()
        
        for page_id, page_content in content.items():
            print(f"\nPage: {page_content['url']}")
            print(f"Title: {page_content['title']}")
            print(f"Words: {page_content['word_count']}")
    
    asyncio.run(test_scraper())