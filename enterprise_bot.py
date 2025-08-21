"""
Enterprise Bot with Authentication Support
Handles authenticated portals like ServiceNow, HR systems, etc.
"""

import asyncio
import aiohttp
from aiohttp import web
import json
import os
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
import hashlib
from cryptography.fernet import Fernet
import base64
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from bs4 import BeautifulSoup
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
from dataclasses import dataclass
import re
from urllib.parse import urljoin, urlparse
import time


@dataclass
class EmployeeData:
    """Structure for employee information"""
    employee_id: str
    name: str
    vacation_days: float
    sick_days: float
    personal_days: float
    next_holiday: str
    department: str
    manager: str
    start_date: str
    benefits: Dict
    recent_requests: List[Dict]
    

class CredentialManager:
    """Secure credential storage and management"""
    
    def __init__(self):
        # Generate or load encryption key
        self.key_file = "enterprise_key.key"
        if os.path.exists(self.key_file):
            with open(self.key_file, 'rb') as f:
                self.key = f.read()
        else:
            self.key = Fernet.generate_key()
            with open(self.key_file, 'wb') as f:
                f.write(self.key)
        
        self.cipher = Fernet(self.key)
        self.credentials_file = "credentials.enc"
        self.credentials = self._load_credentials()
    
    def _load_credentials(self) -> Dict:
        """Load encrypted credentials"""
        if os.path.exists(self.credentials_file):
            with open(self.credentials_file, 'rb') as f:
                encrypted_data = f.read()
                decrypted = self.cipher.decrypt(encrypted_data)
                return json.loads(decrypted.decode())
        return {}
    
    def save_credentials(self, domain: str, username: str, password: str, auth_type: str = "basic"):
        """Save encrypted credentials"""
        self.credentials[domain] = {
            "username": username,
            "password": password,
            "auth_type": auth_type,
            "saved_at": datetime.now().isoformat()
        }
        
        encrypted = self.cipher.encrypt(json.dumps(self.credentials).encode())
        with open(self.credentials_file, 'wb') as f:
            f.write(encrypted)
    
    def get_credentials(self, domain: str) -> Optional[Dict]:
        """Get credentials for a domain"""
        return self.credentials.get(domain)
    
    def delete_credentials(self, domain: str):
        """Remove stored credentials"""
        if domain in self.credentials:
            del self.credentials[domain]
            self.save_credentials("", "", "")  # Trigger save


class ServiceNowAPI:
    """ServiceNow REST API integration"""
    
    def __init__(self, instance: str, username: str, password: str):
        self.instance = instance
        self.base_url = f"https://{instance}.service-now.com/api"
        self.auth = aiohttp.BasicAuth(username, password)
        self.session = None
    
    async def __aenter__(self):
        self.session = aiohttp.ClientSession(auth=self.auth)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def get_user_profile(self) -> Dict:
        """Get current user profile"""
        url = f"{self.base_url}/now/me"
        async with self.session.get(url) as resp:
            if resp.status == 200:
                return await resp.json()
            return {}
    
    async def get_time_off_balance(self, user_id: str) -> Dict:
        """Get time off balance for user"""
        url = f"{self.base_url}/now/table/hr_time_off_balance"
        params = {
            'sysparm_query': f'user={user_id}',
            'sysparm_fields': 'type,balance,used,total'
        }
        
        async with self.session.get(url, params=params) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get('result', [])
            return []
    
    async def get_time_off_requests(self, user_id: str) -> List[Dict]:
        """Get recent time off requests"""
        url = f"{self.base_url}/now/table/hr_time_off_request"
        params = {
            'sysparm_query': f'requested_by={user_id}^ORDERBYDESCsys_created_on',
            'sysparm_limit': '10',
            'sysparm_fields': 'number,state,start_date,end_date,type,total_days'
        }
        
        async with self.session.get(url, params=params) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get('result', [])
            return []
    
    async def get_holidays(self) -> List[Dict]:
        """Get upcoming holidays"""
        url = f"{self.base_url}/now/table/hr_holiday_calendar"
        params = {
            'sysparm_query': f'date>javascript:gs.nowDateTime()',
            'sysparm_limit': '10',
            'sysparm_fields': 'date,description'
        }
        
        async with self.session.get(url, params=params) as resp:
            if resp.status == 200:
                data = await resp.json()
                return data.get('result', [])
            return []


class BrowserAutomation:
    """Selenium-based browser automation for complex portals"""
    
    def __init__(self, headless: bool = True):
        self.headless = headless
        self.driver = None
        
    def start_browser(self):
        """Start Chrome browser"""
        options = Options()
        if self.headless:
            options.add_argument('--headless')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--disable-gpu')
        options.add_argument('--window-size=1920,1080')
        
        # Add user agent to avoid detection
        options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
        
        self.driver = webdriver.Chrome(options=options)
        
    def login_servicenow(self, instance: str, username: str, password: str) -> bool:
        """Login to ServiceNow portal"""
        try:
            url = f"https://{instance}.service-now.com/one_portal"
            self.driver.get(url)
            
            # Wait for login form
            wait = WebDriverWait(self.driver, 10)
            
            # Try to find username field (might be different selectors)
            username_field = wait.until(
                EC.presence_of_element_located((By.ID, "username"))
            )
            username_field.send_keys(username)
            
            password_field = self.driver.find_element(By.ID, "password")
            password_field.send_keys(password)
            
            # Submit form
            submit_button = self.driver.find_element(By.ID, "submitButton")
            submit_button.click()
            
            # Wait for dashboard to load
            wait.until(EC.presence_of_element_located((By.CLASS_NAME, "dashboard")))
            
            return True
            
        except Exception as e:
            print(f"Login failed: {e}")
            return False
    
    def extract_employee_data(self) -> EmployeeData:
        """Extract employee data from portal"""
        try:
            # Wait for page to load
            time.sleep(3)
            
            # Extract various data points
            data = {}
            
            # Try to find vacation balance
            try:
                vacation_elem = self.driver.find_element(By.XPATH, "//span[contains(@class, 'vacation-balance')]")
                data['vacation_days'] = float(vacation_elem.text.replace(' days', ''))
            except:
                data['vacation_days'] = 0
            
            # Try to find employee name
            try:
                name_elem = self.driver.find_element(By.XPATH, "//div[contains(@class, 'user-name')]")
                data['name'] = name_elem.text
            except:
                data['name'] = "Unknown"
            
            # Extract more data points as needed
            # This would be customized based on actual portal structure
            
            return EmployeeData(
                employee_id=data.get('employee_id', ''),
                name=data.get('name', ''),
                vacation_days=data.get('vacation_days', 0),
                sick_days=data.get('sick_days', 0),
                personal_days=data.get('personal_days', 0),
                next_holiday=data.get('next_holiday', ''),
                department=data.get('department', ''),
                manager=data.get('manager', ''),
                start_date=data.get('start_date', ''),
                benefits=data.get('benefits', {}),
                recent_requests=data.get('recent_requests', [])
            )
            
        except Exception as e:
            print(f"Data extraction failed: {e}")
            return None
    
    def get_page_content(self) -> str:
        """Get full page HTML"""
        return self.driver.page_source
    
    def close(self):
        """Close browser"""
        if self.driver:
            self.driver.quit()


class EnterpriseBot:
    """Main enterprise bot with multiple authentication methods"""
    
    def __init__(self, domain: str):
        self.domain = domain
        self.base_url = f"https://{domain}" if not domain.startswith('http') else domain
        
        # Parse domain to get instance name
        parsed = urlparse(self.base_url)
        self.instance = parsed.hostname.split('.')[0]
        
        # Initialize components
        self.credential_manager = CredentialManager()
        self.session = None
        self.api_client = None
        self.browser = None
        
        # Data storage
        self.employee_data = None
        self.cached_pages = {}
        self.chunks = []
        
        # Initialize AI components
        self._init_ai()
        
        # Status tracking
        self.status = {
            'authenticated': False,
            'method': None,  # 'api', 'browser', 'session'
            'last_update': None,
            'error': None
        }
    
    def _init_ai(self):
        """Initialize AI components"""
        # ChromaDB for storing extracted data
        self.chroma_client = chromadb.PersistentClient(
            path="./enterprise_chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Create collection for this domain
        safe_name = re.sub(r'[^a-zA-Z0-9]', '_', self.domain)[:50]
        collection_name = f"enterprise_{safe_name}"
        
        try:
            self.collection = self.chroma_client.get_collection(collection_name)
        except:
            self.collection = self.chroma_client.create_collection(
                name=collection_name,
                metadata={"domain": self.domain}
            )
        
        # Initialize Gemini
        genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")
        self.gemini_model = genai.GenerativeModel('gemini-1.5-flash')
    
    async def authenticate(self, username: str, password: str, method: str = "auto") -> bool:
        """Authenticate using specified method"""
        try:
            if method == "auto":
                # Try API first, then browser
                if await self._auth_api(username, password):
                    return True
                return await self._auth_browser(username, password)
            elif method == "api":
                return await self._auth_api(username, password)
            elif method == "browser":
                return await self._auth_browser(username, password)
            else:
                return False
                
        except Exception as e:
            self.status['error'] = str(e)
            return False
    
    async def _auth_api(self, username: str, password: str) -> bool:
        """Authenticate using ServiceNow API"""
        try:
            self.api_client = ServiceNowAPI(self.instance, username, password)
            async with self.api_client as client:
                profile = await client.get_user_profile()
                if profile:
                    self.status['authenticated'] = True
                    self.status['method'] = 'api'
                    self.status['last_update'] = datetime.now().isoformat()
                    
                    # Save credentials securely
                    self.credential_manager.save_credentials(
                        self.domain, username, password, "api"
                    )
                    return True
            return False
            
        except Exception as e:
            print(f"API auth failed: {e}")
            return False
    
    async def _auth_browser(self, username: str, password: str) -> bool:
        """Authenticate using browser automation"""
        try:
            self.browser = BrowserAutomation(headless=True)
            self.browser.start_browser()
            
            if self.browser.login_servicenow(self.instance, username, password):
                self.status['authenticated'] = True
                self.status['method'] = 'browser'
                self.status['last_update'] = datetime.now().isoformat()
                
                # Save credentials securely
                self.credential_manager.save_credentials(
                    self.domain, username, password, "browser"
                )
                return True
                
            return False
            
        except Exception as e:
            print(f"Browser auth failed: {e}")
            return False
    
    async def fetch_employee_data(self) -> EmployeeData:
        """Fetch employee data using authenticated session"""
        if not self.status['authenticated']:
            raise Exception("Not authenticated")
        
        if self.status['method'] == 'api':
            return await self._fetch_via_api()
        elif self.status['method'] == 'browser':
            return await self._fetch_via_browser()
        else:
            raise Exception("Unknown authentication method")
    
    async def _fetch_via_api(self) -> EmployeeData:
        """Fetch data using API"""
        async with ServiceNowAPI(self.instance, 
                                 self.credential_manager.get_credentials(self.domain)['username'],
                                 self.credential_manager.get_credentials(self.domain)['password']) as client:
            
            # Get user profile
            profile = await client.get_user_profile()
            user_id = profile.get('result', {}).get('sys_id')
            
            # Get time off balance
            time_off = await client.get_time_off_balance(user_id)
            
            # Get recent requests
            requests = await client.get_time_off_requests(user_id)
            
            # Get holidays
            holidays = await client.get_holidays()
            
            # Parse and structure data
            vacation_days = 0
            sick_days = 0
            personal_days = 0
            
            for balance in time_off:
                if 'vacation' in balance.get('type', '').lower():
                    vacation_days = float(balance.get('balance', 0))
                elif 'sick' in balance.get('type', '').lower():
                    sick_days = float(balance.get('balance', 0))
                elif 'personal' in balance.get('type', '').lower():
                    personal_days = float(balance.get('balance', 0))
            
            next_holiday = holidays[0].get('description', '') if holidays else ''
            
            self.employee_data = EmployeeData(
                employee_id=user_id,
                name=profile.get('result', {}).get('name', ''),
                vacation_days=vacation_days,
                sick_days=sick_days,
                personal_days=personal_days,
                next_holiday=next_holiday,
                department=profile.get('result', {}).get('department', ''),
                manager=profile.get('result', {}).get('manager', ''),
                start_date=profile.get('result', {}).get('start_date', ''),
                benefits={},
                recent_requests=requests
            )
            
            # Index this data for AI queries
            self._index_employee_data()
            
            return self.employee_data
    
    async def _fetch_via_browser(self) -> EmployeeData:
        """Fetch data using browser"""
        if not self.browser:
            raise Exception("Browser not initialized")
        
        self.employee_data = self.browser.extract_employee_data()
        
        # Also get page content for AI processing
        page_content = self.browser.get_page_content()
        self._process_page_content(page_content)
        
        # Index for AI
        self._index_employee_data()
        
        return self.employee_data
    
    def _process_page_content(self, html: str):
        """Process HTML content for AI indexing"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # Remove scripts and styles
        for script in soup(['script', 'style']):
            script.decompose()
        
        # Extract text
        text = soup.get_text()
        lines = [line.strip() for line in text.splitlines()]
        text = ' '.join(line for line in lines if line)
        
        # Create chunks
        words = text.split()
        chunk_size = 500
        
        for i in range(0, len(words), chunk_size):
            chunk_text = ' '.join(words[i:i+chunk_size])
            self.chunks.append({
                'text': chunk_text,
                'source': 'employee_portal',
                'timestamp': datetime.now().isoformat()
            })
    
    def _index_employee_data(self):
        """Index employee data for AI queries"""
        if not self.employee_data:
            return
        
        # Create searchable text from employee data
        texts = [
            f"Employee name: {self.employee_data.name}",
            f"Vacation days remaining: {self.employee_data.vacation_days}",
            f"Sick days remaining: {self.employee_data.sick_days}",
            f"Personal days remaining: {self.employee_data.personal_days}",
            f"Next company holiday: {self.employee_data.next_holiday}",
            f"Department: {self.employee_data.department}",
            f"Manager: {self.employee_data.manager}",
            f"Start date: {self.employee_data.start_date}"
        ]
        
        # Add recent requests
        for req in self.employee_data.recent_requests:
            texts.append(f"Time off request: {req.get('type')} from {req.get('start_date')} to {req.get('end_date')}")
        
        # Index in ChromaDB
        self.collection.add(
            documents=texts,
            metadatas=[{"type": "employee_data", "field": field} for field in range(len(texts))],
            ids=[f"emp_data_{i}" for i in range(len(texts))]
        )
        
        # Also index any chunks from page content
        if self.chunks:
            self.collection.add(
                documents=[c['text'] for c in self.chunks],
                metadatas=[{"type": "page_content", "timestamp": c['timestamp']} for c in self.chunks],
                ids=[f"chunk_{i}" for i in range(len(self.chunks))]
            )
    
    async def chat(self, query: str) -> Dict:
        """Chat with AI about employee data"""
        if not self.status['authenticated']:
            return {
                'response': 'Please authenticate first to access employee data.',
                'authenticated': False
            }
        
        # Search for relevant information
        results = self.collection.query(
            query_texts=[query],
            n_results=5
        )
        
        # Build context
        context = "\n".join(results['documents'][0]) if results['documents'][0] else "No data found"
        
        # Add current employee data if available
        if self.employee_data:
            context += f"\n\nCurrent Employee Status:\n"
            context += f"- Name: {self.employee_data.name}\n"
            context += f"- Vacation Days: {self.employee_data.vacation_days}\n"
            context += f"- Sick Days: {self.employee_data.sick_days}\n"
            context += f"- Personal Days: {self.employee_data.personal_days}\n"
            context += f"- Next Holiday: {self.employee_data.next_holiday}\n"
        
        # Generate response
        prompt = f"""You are an HR assistant helping an employee with their questions.
        
Employee Portal Data:
{context}

Employee Question: {query}

Provide a helpful, accurate response based on the available data. If specific information is not available, say so clearly."""
        
        response = self.gemini_model.generate_content(prompt)
        
        return {
            'response': response.text,
            'authenticated': True,
            'data_source': self.status['method'],
            'last_update': self.status['last_update']
        }
    
    def close(self):
        """Cleanup resources"""
        if self.browser:
            self.browser.close()
        if self.session:
            asyncio.create_task(self.session.close())


class EnterpriseAPI:
    """API server for enterprise bot"""
    
    def __init__(self):
        self.bots = {}
    
    async def handle_authenticate(self, request):
        """Handle authentication request"""
        try:
            data = await request.json()
            domain = data.get('domain')
            username = data.get('username')
            password = data.get('password')
            method = data.get('method', 'auto')
            
            if not all([domain, username, password]):
                return web.json_response({
                    'error': 'Domain, username, and password required'
                }, status=400)
            
            # Create or get bot
            if domain not in self.bots:
                self.bots[domain] = EnterpriseBot(domain)
            
            bot = self.bots[domain]
            
            # Authenticate
            success = await bot.authenticate(username, password, method)
            
            if success:
                # Fetch initial data
                await bot.fetch_employee_data()
                
                return web.json_response({
                    'success': True,
                    'message': 'Authentication successful',
                    'method': bot.status['method']
                })
            else:
                return web.json_response({
                    'success': False,
                    'error': bot.status.get('error', 'Authentication failed')
                })
                
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def handle_data(self, request):
        """Get employee data"""
        domain = request.match_info.get('domain')
        
        if domain not in self.bots:
            return web.json_response({
                'error': 'Not authenticated'
            }, status=401)
        
        bot = self.bots[domain]
        
        if not bot.status['authenticated']:
            return web.json_response({
                'error': 'Not authenticated'
            }, status=401)
        
        try:
            data = await bot.fetch_employee_data()
            
            return web.json_response({
                'success': True,
                'data': {
                    'name': data.name,
                    'vacation_days': data.vacation_days,
                    'sick_days': data.sick_days,
                    'personal_days': data.personal_days,
                    'next_holiday': data.next_holiday,
                    'department': data.department,
                    'manager': data.manager,
                    'recent_requests': data.recent_requests[:5]  # Last 5 requests
                }
            })
            
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def handle_chat(self, request):
        """Handle chat with employee data context"""
        try:
            data = await request.json()
            domain = data.get('domain')
            query = data.get('query')
            
            if domain not in self.bots:
                return web.json_response({
                    'error': 'Not authenticated'
                }, status=401)
            
            bot = self.bots[domain]
            result = await bot.chat(query)
            
            return web.json_response(result)
            
        except Exception as e:
            return web.json_response({
                'error': str(e)
            }, status=500)
    
    async def handle_logout(self, request):
        """Handle logout"""
        domain = request.match_info.get('domain')
        
        if domain in self.bots:
            self.bots[domain].close()
            del self.bots[domain]
        
        return web.json_response({
            'success': True,
            'message': 'Logged out successfully'
        })
    
    def run(self):
        """Run the API server"""
        from aiohttp_cors import setup, ResourceOptions
        
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/enterprise/authenticate', self.handle_authenticate)
        app.router.add_get('/api/enterprise/data/{domain}', self.handle_data)
        app.router.add_post('/api/enterprise/chat', self.handle_chat)
        app.router.add_post('/api/enterprise/logout/{domain}', self.handle_logout)
        
        # Serve frontend
        frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
        if os.path.exists(frontend_path):
            app.router.add_static('/', path=frontend_path, name='static')
        
        # Setup CORS
        cors = setup(app, defaults={
            "*": ResourceOptions(
                allow_credentials=True,
                expose_headers="*",
                allow_headers="*",
                allow_methods="*"
            )
        })
        
        for route in list(app.router.routes()):
            cors.add(route)
        
        print("""
============================================
     Enterprise Bot v1.0         
============================================
  Features:
  [+] ServiceNow API Integration
  [+] Browser Automation Support
  [+] Secure Credential Storage
  [+] Employee Data Extraction
  [+] AI-Powered Q&A
  
  Status: Running                         
  URL: http://localhost:8082              
============================================
        """)
        
        web.run_app(app, host='127.0.0.1', port=8082)


if __name__ == '__main__':
    api = EnterpriseAPI()
    api.run()