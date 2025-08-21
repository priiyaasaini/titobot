"""
Session-Based Bot - Works with Browser Extension
No credentials needed - uses your existing browser session
"""

import asyncio
import aiohttp
from aiohttp import web
from aiohttp_cors import setup, ResourceOptions
import json
from typing import Dict, List, Optional
from datetime import datetime
import chromadb
from chromadb.config import Settings
import google.generativeai as genai
from dataclasses import dataclass, asdict
import re


@dataclass
class SessionData:
    """Browser session data"""
    url: str
    cookies: List[Dict]
    domain: str
    timestamp: str
    tab_id: Optional[int] = None


@dataclass 
class ExtractedData:
    """Data extracted from portal pages"""
    employee_name: Optional[str] = None
    vacation_days: Optional[float] = None
    sick_days: Optional[float] = None
    personal_days: Optional[float] = None
    department: Optional[str] = None
    manager: Optional[str] = None
    extracted_text: List[Dict] = None
    timestamp: Optional[str] = None
    url: Optional[str] = None


class SessionBot:
    """Bot that uses browser session data"""
    
    def __init__(self):
        # Store active sessions from browser extension
        self.sessions = {}
        
        # Store extracted employee data
        self.employee_data = {}
        
        # Initialize AI components
        self._init_ai()
        
        # Data cache
        self.data_cache = {}
        
    def _init_ai(self):
        """Initialize AI components"""
        # ChromaDB for storing extracted data
        self.chroma_client = chromadb.PersistentClient(
            path="./session_chroma_db",
            settings=Settings(anonymized_telemetry=False)
        )
        
        # Create or get collection
        try:
            self.collection = self.chroma_client.get_collection("session_data")
        except:
            self.collection = self.chroma_client.create_collection(
                name="session_data",
                metadata={"type": "session_based"}
            )
        
        # Initialize Gemini
        genai.configure(api_key="AIzaSyA5-m13gpaC0HMgkNehRh3vF_lnJ4WJnyY")
        self.gemini_model = genai.GenerativeModel('gemini-1.5-flash')
    
    def update_session(self, domain: str, session_data: Dict):
        """Update session data from browser extension"""
        self.sessions[domain] = SessionData(
            url=session_data.get('url'),
            cookies=session_data.get('cookies', []),
            domain=domain,
            timestamp=session_data.get('timestamp'),
            tab_id=session_data.get('tabId')
        )
        print(f"Session updated for {domain}")
    
    def process_extracted_data(self, data: Dict) -> ExtractedData:
        """Process data extracted by content script"""
        extracted = ExtractedData()
        
        # Extract employee info
        if 'employeeInfo' in data:
            extracted.employee_name = data['employeeInfo'].get('name')
        
        # Extract leave data (new universal format)
        if 'leaveData' in data:
            ld = data['leaveData']
            if ld.get('sickDays'):
                extracted.sick_days = float(ld.get('sickDays', 0))
            if ld.get('vacationDays'):
                extracted.vacation_days = float(ld.get('vacationDays', 0))
            if ld.get('personalDays'):
                extracted.personal_days = float(ld.get('personalDays', 0))
        
        # Extract points data
        if 'pointsData' in data:
            pd = data['pointsData']
            if pd.get('balance'):
                if not extracted.extracted_text:
                    extracted.extracted_text = []
                extracted.extracted_text.append({'text': f"Gift points: {pd['balance']}"})
        
        # Legacy format support
        if 'timeOffData' in data:
            tod = data['timeOffData']
            if not extracted.vacation_days:
                extracted.vacation_days = tod.get('vacation', tod.get('pto', 0))
            if not extracted.sick_days:
                extracted.sick_days = tod.get('sick', 0)
            if not extracted.personal_days:
                extracted.personal_days = tod.get('personal', 0)
        
        # Store extracted text for further analysis
        extracted.extracted_text = data.get('extractedText', [])
        extracted.timestamp = data.get('timestamp')
        extracted.url = data.get('url')
        
        # Parse extracted text for additional info
        for item in extracted.extracted_text:
            if isinstance(item, dict):
                text = str(item.get('text', '')).lower()
                
                # Look for vacation/PTO information
                if 'vacation' in text or 'pto' in text:
                    match = re.search(r'(\d+\.?\d*)\s*(days?|hours?)', text)
                    if match and not extracted.vacation_days:
                        extracted.vacation_days = float(match.group(1))
                
                # Look for sick leave
                if 'sick' in text:
                    match = re.search(r'(\d+\.?\d*)\s*(days?|hours?)', text)
                    if match and not extracted.sick_days:
                        extracted.sick_days = float(match.group(1))
                
                # Look for manager
                if 'manager' in text or 'supervisor' in text:
                    # Extract name after "manager:" or similar
                    match = re.search(r'(?:manager|supervisor)[:\s]+([A-Za-z\s]+)', text, re.IGNORECASE)
                    if match and not extracted.manager:
                        extracted.manager = match.group(1).strip()
                
                # Look for department
                if 'department' in text or 'dept' in text:
                    match = re.search(r'(?:department|dept)[:\s]+([A-Za-z\s]+)', text, re.IGNORECASE)
                    if match and not extracted.department:
                        extracted.department = match.group(1).strip()
        
        return extracted
    
    def store_employee_data(self, domain: str, data: ExtractedData):
        """Store extracted employee data"""
        self.employee_data[domain] = data
        
        # Index in ChromaDB for AI queries
        texts = []
        metadatas = []
        ids = []
        
        if data.employee_name:
            texts.append(f"Employee name: {data.employee_name}")
            metadatas.append({"field": "name", "domain": domain})
            ids.append(f"{domain}_name")
        
        if data.vacation_days is not None:
            texts.append(f"Vacation days available: {data.vacation_days}")
            metadatas.append({"field": "vacation", "domain": domain})
            ids.append(f"{domain}_vacation")
        
        if data.sick_days is not None:
            texts.append(f"Sick days available: {data.sick_days}")
            metadatas.append({"field": "sick", "domain": domain})
            ids.append(f"{domain}_sick")
        
        if data.personal_days is not None:
            texts.append(f"Personal days available: {data.personal_days}")
            metadatas.append({"field": "personal", "domain": domain})
            ids.append(f"{domain}_personal")
        
        if data.department:
            texts.append(f"Department: {data.department}")
            metadatas.append({"field": "department", "domain": domain})
            ids.append(f"{domain}_dept")
        
        if data.manager:
            texts.append(f"Manager: {data.manager}")
            metadatas.append({"field": "manager", "domain": domain})
            ids.append(f"{domain}_manager")
        
        # Add extracted text
        for i, item in enumerate(data.extracted_text[:20]):  # Limit to 20 items
            if isinstance(item, dict):
                text = str(item.get('text', ''))
                if text:
                    texts.append(text)
                    metadatas.append({"field": "extracted", "domain": domain})
                    ids.append(f"{domain}_text_{i}")
        
        if texts:
            # Upsert to handle updates
            self.collection.upsert(
                documents=texts,
                metadatas=metadatas,
                ids=ids
            )
            print(f"Indexed {len(texts)} items for {domain}")
    
    async def fetch_with_session(self, url: str, domain: str) -> Optional[str]:
        """Fetch URL using stored session cookies"""
        if domain not in self.sessions:
            return None
        
        session = self.sessions[domain]
        
        # Convert cookies to header format
        cookie_header = "; ".join([f"{c['name']}={c['value']}" for c in session.cookies])
        
        headers = {
            'Cookie': cookie_header,
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        try:
            async with aiohttp.ClientSession() as http_session:
                async with http_session.get(url, headers=headers) as response:
                    if response.status == 200:
                        return await response.text()
        except Exception as e:
            print(f"Error fetching {url}: {e}")
        
        return None
    
    async def chat(self, query: str, domain: str) -> Dict:
        """Chat with AI about employee data"""
        # Check if we have data for this domain
        if domain not in self.employee_data and domain not in self.sessions:
            return {
                'response': 'No active session found. Please log into your portal and use the browser extension to capture your session.',
                'has_session': False
            }
        
        # Search for relevant information
        results = self.collection.query(
            query_texts=[query],
            where={"domain": domain},
            n_results=10
        )
        
        # Build context
        context = "\n".join(results['documents'][0]) if results['documents'][0] else ""
        
        # Add current employee data
        if domain in self.employee_data:
            data = self.employee_data[domain]
            context += f"\n\nCurrent Employee Information:\n"
            if data.employee_name:
                context += f"- Name: {data.employee_name}\n"
            if data.vacation_days is not None:
                context += f"- Vacation Days: {data.vacation_days}\n"
            if data.sick_days is not None:
                context += f"- Sick Days: {data.sick_days}\n"
            if data.personal_days is not None:
                context += f"- Personal Days: {data.personal_days}\n"
            if data.department:
                context += f"- Department: {data.department}\n"
            if data.manager:
                context += f"- Manager: {data.manager}\n"
        
        # Generate response
        prompt = f"""You are an HR assistant helping an employee with their questions.
        
Available Employee Data:
{context}

Employee Question: {query}

Provide a helpful, accurate response based on the available data. If specific information is not available, say so clearly.
Keep your response concise and directly answer the question."""
        
        try:
            response = self.gemini_model.generate_content(prompt)
            
            return {
                'response': response.text,
                'has_session': True,
                'data_timestamp': self.employee_data[domain].timestamp if domain in self.employee_data else None
            }
        except Exception as e:
            return {
                'response': f"I encountered an error processing your request: {str(e)}",
                'has_session': True,
                'error': True
            }


class SessionBotAPI:
    """API server for session-based bot"""
    
    def __init__(self):
        self.bot = SessionBot()
    
    async def handle_session_cookies(self, request):
        """Receive session cookies from browser extension"""
        try:
            data = await request.json()
            domain = data.get('domain') or (data.get('url') and aiohttp.helpers.get_host(data.get('url')))
            
            if domain:
                self.bot.update_session(domain, data)
                return web.json_response({'success': True, 'message': 'Session updated'})
            
            return web.json_response({'error': 'No domain provided'}, status=400)
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_extracted_data(self, request):
        """Receive extracted data from content script"""
        try:
            data = await request.json()
            
            # Log received data
            print(f"\n=== DATA RECEIVED ===")
            print(f"URL: {data.get('url', 'unknown')}")
            print(f"Domain: {data.get('domain', 'unknown')}")
            print(f"Leave Data: {data.get('leaveData', {})}")
            print(f"Points Data: {data.get('pointsData', {})}")
            print(f"Extracted Text Count: {len(data.get('extractedText', []))}")
            print("=" * 30)
            
            # Get domain from URL
            url = data.get('url', '')
            domain = data.get('domain', '')
            if not domain and url:
                from urllib.parse import urlparse
                domain = urlparse(url).hostname
            if not domain:
                domain = 'unknown'
            
            # Process and store data
            extracted = self.bot.process_extracted_data(data)
            self.bot.store_employee_data(domain, extracted)
            
            # Log what was stored
            print(f"\n=== DATA STORED ===")
            print(f"Domain: {domain}")
            print(f"Sick Days: {extracted.sick_days}")
            print(f"Vacation Days: {extracted.vacation_days}")
            print(f"Employee Name: {extracted.employee_name}")
            print("=" * 30)
            
            return web.json_response({
                'success': True,
                'extracted': {
                    'employee_name': extracted.employee_name,
                    'vacation_days': extracted.vacation_days,
                    'sick_days': extracted.sick_days,
                    'personal_days': extracted.personal_days
                }
            })
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_sync(self, request):
        """Sync all sessions from extension"""
        try:
            sessions = await request.json()
            
            for domain, session_data in sessions.items():
                self.bot.update_session(domain, session_data)
            
            return web.json_response({
                'success': True,
                'synced': len(sessions)
            })
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_status(self, request):
        """Get bot status"""
        return web.json_response({
            'status': 'online',
            'sessions': list(self.bot.sessions.keys()),
            'data_available': list(self.bot.employee_data.keys())
        })
    
    async def handle_chat(self, request):
        """Handle chat requests"""
        try:
            data = await request.json()
            query = data.get('query', '')
            domain = data.get('domain', '')
            
            # If no domain specified, try to use the first available
            if not domain and self.bot.employee_data:
                domain = list(self.bot.employee_data.keys())[0]
            
            result = await self.bot.chat(query, domain)
            return web.json_response(result)
            
        except Exception as e:
            return web.json_response({'error': str(e)}, status=500)
    
    async def handle_get_data(self, request):
        """Get stored employee data"""
        domain = request.match_info.get('domain', '')
        
        # If no domain, return all available
        if not domain:
            data = {}
            for d, emp_data in self.bot.employee_data.items():
                data[d] = {
                    'employee_name': emp_data.employee_name,
                    'vacation_days': emp_data.vacation_days,
                    'sick_days': emp_data.sick_days,
                    'personal_days': emp_data.personal_days,
                    'department': emp_data.department,
                    'manager': emp_data.manager,
                    'timestamp': emp_data.timestamp
                }
            return web.json_response(data)
        
        if domain in self.bot.employee_data:
            emp_data = self.bot.employee_data[domain]
            return web.json_response({
                'employee_name': emp_data.employee_name,
                'vacation_days': emp_data.vacation_days,
                'sick_days': emp_data.sick_days,
                'personal_days': emp_data.personal_days,
                'department': emp_data.department,
                'manager': emp_data.manager,
                'timestamp': emp_data.timestamp
            })
        
        return web.json_response({'error': 'No data for domain'}, status=404)
    
    def run(self):
        """Run the API server"""
        app = web.Application()
        
        # Add routes
        app.router.add_post('/api/session/cookies', self.handle_session_cookies)
        app.router.add_post('/api/session/data', self.handle_extracted_data)
        app.router.add_post('/api/session/sync', self.handle_sync)
        app.router.add_get('/api/session/status', self.handle_status)
        app.router.add_post('/api/session/chat', self.handle_chat)
        app.router.add_get('/api/session/employee/{domain}', self.handle_get_data)
        app.router.add_get('/api/session/employee', self.handle_get_data)
        
        # Serve frontend
        import os
        frontend_path = os.path.join(os.path.dirname(__file__), 'frontend')
        if os.path.exists(frontend_path):
            app.router.add_static('/', path=frontend_path, name='static')
        
        # Setup CORS for extension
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
     Session-Based Bot v1.0         
============================================
  No Credentials Required!
  
  How to use:
  1. Install the browser extension
  2. Log into your portal normally
  3. Extension captures your session
  4. Ask questions about your data
  
  Features:
  [+] Uses existing browser session
  [+] No password storage needed
  [+] Real-time data extraction
  [+] AI-powered Q&A
  
  Status: Running                         
  URL: http://localhost:8083              
============================================
        """)
        
        web.run_app(app, host='127.0.0.1', port=8083)


if __name__ == '__main__':
    api = SessionBotAPI()
    api.run()