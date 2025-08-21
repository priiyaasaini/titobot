"""
OpenAI Chatbot for TitoBot (Alternative to Claude)
Handles conversational AI interactions using OpenAI GPT models
"""

import logging
from typing import List, Dict, Optional, Generator
import json
from datetime import datetime
import asyncio

logger = logging.getLogger(__name__)


class OpenAIChatbot:
    """Manages conversations using OpenAI GPT models"""
    
    def __init__(self, config: Dict, chromadb_manager):
        self.config = config
        self.chromadb_manager = chromadb_manager
        
        # Try OpenAI if available
        try:
            import openai
            from openai import OpenAI
            
            api_key = config.get('openai', {}).get('api_key')
            if api_key and api_key != "YOUR_OPENAI_API_KEY_HERE":
                self.client = OpenAI(api_key=api_key)
                self.provider = 'openai'
            else:
                # Fallback to mock responses if no API key
                self.client = None
                self.provider = 'mock'
                logger.warning("No OpenAI API key configured. Using mock responses.")
        except ImportError:
            self.client = None
            self.provider = 'mock'
            logger.warning("OpenAI library not installed. Using mock responses.")
        
        self.model = config.get('openai', {}).get('model', 'gpt-4o-mini')
        self.max_tokens = config.get('openai', {}).get('max_tokens', 4096)
        self.temperature = config.get('openai', {}).get('temperature', 0.7)
        
        # Conversation settings
        self.memory_window = config.get('conversation', {}).get('memory_window', 10)
        self.context_length = config.get('conversation', {}).get('context_length', 3000)
        
        # Conversation history
        self.conversations = {}
    
    def get_system_prompt(self, domain: str) -> str:
        """Generate system prompt for the chatbot"""
        return f"""You are an intelligent assistant helping users navigate and understand content from {domain}.
        
Your role is to:
1. Answer questions based on the website's content accurately and helpfully
2. Provide relevant information from the website when asked
3. Guide users to find what they're looking for
4. Maintain a friendly, professional tone
5. Cite sources when providing specific information

When answering:
- Be concise but comprehensive
- If information isn't available in the website content, say so clearly
- Suggest related topics or pages when appropriate
- Format responses using markdown for better readability

Remember: You have access to the website's content through a vector database. Use the provided context to answer questions accurately."""
    
    def retrieve_context(self, query: str, n_results: int = 5) -> List[Dict]:
        """Retrieve relevant context from ChromaDB"""
        search_results = self.chromadb_manager.search(query, n_results=n_results)
        return search_results.get('results', [])
    
    def format_context(self, context_results: List[Dict]) -> str:
        """Format retrieved context for inclusion in prompt"""
        if not context_results:
            return "No relevant context found."
        
        formatted_parts = []
        for i, result in enumerate(context_results, 1):
            metadata = result.get('metadata', {})
            content = result.get('content', '')
            
            # Truncate long content
            if len(content) > 500:
                content = content[:500] + "..."
            
            formatted_parts.append(
                f"[Source {i}] {metadata.get('title', 'Untitled')} - {metadata.get('url', '')}\n"
                f"{content}\n"
            )
        
        return "\n---\n".join(formatted_parts)
    
    def prepare_messages(self, 
                        query: str, 
                        conversation_id: str,
                        context: str,
                        domain: str) -> List[Dict]:
        """Prepare messages for OpenAI API"""
        messages = [
            {"role": "system", "content": self.get_system_prompt(domain)}
        ]
        
        # Add conversation history
        if conversation_id in self.conversations:
            history = self.conversations[conversation_id][-self.memory_window:]
            messages.extend(history)
        
        # Add current query with context
        user_message = f"""Context from the website:
---
{context}
---

User Question: {query}

Please answer based on the provided context. If the information isn't available in the context, say so clearly."""
        
        messages.append({
            "role": "user",
            "content": user_message
        })
        
        return messages
    
    def generate_mock_response(self, query: str, context_results: List[Dict]) -> str:
        """Generate a mock response when no API is available"""
        if not context_results:
            return f"I understand you're asking about '{query}'. However, I couldn't find specific information about this in the indexed website content. Please make sure the website has been properly indexed, or try rephrasing your question."
        
        # Create a simple response based on context
        metadata = context_results[0].get('metadata', {})
        content_preview = context_results[0].get('content', '')[:200]
        
        return f"""Based on the indexed content from {metadata.get('url', 'the website')}, here's what I found related to your query about '{query}':

{content_preview}...

[Note: This is a simplified response. To get better AI-powered answers, please configure an OpenAI API key in the titobot_config.yaml file]

Source: {metadata.get('url', 'Website content')}"""
    
    def generate_response(self, 
                         query: str,
                         conversation_id: Optional[str] = None,
                         domain: str = "the website") -> Dict:
        """Generate a response to user query"""
        try:
            # Generate conversation ID if not provided
            if not conversation_id:
                conversation_id = f"conv_{datetime.now().timestamp()}"
            
            # Retrieve relevant context
            context_results = self.retrieve_context(query)
            formatted_context = self.format_context(context_results)
            
            # If no API client, use mock response
            if not self.client:
                response_text = self.generate_mock_response(query, context_results)
            else:
                # Prepare messages
                messages = self.prepare_messages(query, conversation_id, formatted_context, domain)
                
                # Call OpenAI API
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    max_tokens=self.max_tokens,
                    temperature=self.temperature
                )
                
                # Extract response text
                response_text = response.choices[0].message.content if response.choices else ""
            
            # Update conversation history
            if conversation_id not in self.conversations:
                self.conversations[conversation_id] = []
            
            self.conversations[conversation_id].append({
                "role": "user",
                "content": query
            })
            self.conversations[conversation_id].append({
                "role": "assistant",
                "content": response_text
            })
            
            # Keep conversation history within limits
            if len(self.conversations[conversation_id]) > self.memory_window * 2:
                self.conversations[conversation_id] = self.conversations[conversation_id][-(self.memory_window * 2):]
            
            return {
                'response': response_text,
                'conversation_id': conversation_id,
                'sources': [r.get('metadata', {}).get('url') for r in context_results if r.get('metadata', {}).get('url')],
                'context_used': len(context_results),
                'provider': self.provider
            }
            
        except Exception as e:
            logger.error(f"Error generating response: {str(e)}")
            
            # Fallback to mock response on error
            context_results = self.retrieve_context(query)
            response_text = self.generate_mock_response(query, context_results)
            
            return {
                'response': response_text,
                'conversation_id': conversation_id if conversation_id else f"conv_{datetime.now().timestamp()}",
                'sources': [r.get('metadata', {}).get('url') for r in context_results if r.get('metadata', {}).get('url')],
                'context_used': len(context_results),
                'provider': 'mock',
                'error_fallback': True
            }
    
    def clear_conversation(self, conversation_id: str):
        """Clear conversation history"""
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]
            logger.info(f"Cleared conversation: {conversation_id}")