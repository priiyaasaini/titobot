"""
Claude Chatbot for TitoBot
Handles conversational AI interactions using Anthropic's Claude
"""

import anthropic
import logging
from typing import List, Dict, Optional, Generator
import json
from datetime import datetime
import asyncio

logger = logging.getLogger(__name__)


class ClaudeChatbot:
    """Manages conversations using Claude AI"""
    
    def __init__(self, config: Dict, chromadb_manager):
        self.config = config
        self.chromadb_manager = chromadb_manager
        
        # Initialize Claude client
        self.client = anthropic.Anthropic(
            api_key=config.get('claude', {}).get('api_key')
        )
        
        self.model = config.get('claude', {}).get('model', 'claude-3-5-sonnet-latest')
        self.max_tokens = config.get('claude', {}).get('max_tokens', 4096)
        self.temperature = config.get('claude', {}).get('temperature', 0.7)
        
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
                        context: str) -> List[Dict]:
        """Prepare messages for Claude API"""
        messages = []
        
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
            
            # Prepare messages
            messages = self.prepare_messages(query, conversation_id, formatted_context)
            
            # Call Claude API
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                system=self.get_system_prompt(domain),
                messages=messages
            )
            
            # Extract response text
            response_text = response.content[0].text if response.content else ""
            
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
                'context_used': len(context_results)
            }
            
        except Exception as e:
            logger.error(f"Error generating response: {str(e)}")
            return {
                'error': str(e),
                'response': "I apologize, but I encountered an error while processing your request. Please try again."
            }
    
    def stream_response(self,
                       query: str,
                       conversation_id: Optional[str] = None,
                       domain: str = "the website") -> Generator:
        """Stream response from Claude"""
        try:
            # Generate conversation ID if not provided
            if not conversation_id:
                conversation_id = f"conv_{datetime.now().timestamp()}"
            
            # Retrieve relevant context
            context_results = self.retrieve_context(query)
            formatted_context = self.format_context(context_results)
            
            # Prepare messages
            messages = self.prepare_messages(query, conversation_id, formatted_context)
            
            # Stream from Claude API
            with self.client.messages.stream(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                system=self.get_system_prompt(domain),
                messages=messages
            ) as stream:
                full_response = ""
                for text in stream.text_stream:
                    full_response += text
                    yield {
                        'type': 'content',
                        'content': text
                    }
                
                # Update conversation history
                if conversation_id not in self.conversations:
                    self.conversations[conversation_id] = []
                
                self.conversations[conversation_id].append({
                    "role": "user",
                    "content": query
                })
                self.conversations[conversation_id].append({
                    "role": "assistant",
                    "content": full_response
                })
                
                # Send final metadata
                yield {
                    'type': 'metadata',
                    'conversation_id': conversation_id,
                    'sources': [r.get('metadata', {}).get('url') for r in context_results if r.get('metadata', {}).get('url')],
                    'context_used': len(context_results)
                }
                
        except Exception as e:
            logger.error(f"Error in stream response: {str(e)}")
            yield {
                'type': 'error',
                'error': str(e)
            }
    
    def clear_conversation(self, conversation_id: str):
        """Clear conversation history"""
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]
            logger.info(f"Cleared conversation: {conversation_id}")
    
    def get_conversation_history(self, conversation_id: str) -> List[Dict]:
        """Get conversation history"""
        return self.conversations.get(conversation_id, [])