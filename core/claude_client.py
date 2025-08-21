"""
Claude API Client
Handles interactions with Anthropic's Claude API for response generation
"""

import anthropic
from typing import List, Dict, Optional, AsyncGenerator
import asyncio
import json
from dataclasses import dataclass
import os


@dataclass 
class ClaudeConfig:
    """Configuration for Claude API"""
    api_key: str
    model: str = "claude-3-sonnet-20240229"
    max_tokens: int = 1000
    temperature: float = 0.7
    system_prompt: Optional[str] = None


class ClaudeClient:
    """Client for interacting with Claude API"""
    
    def __init__(self, config: ClaudeConfig = None):
        if config:
            self.config = config
        else:
            # Use API key from environment
            import os
            api_key = os.environ.get('ANTHROPIC_API_KEY', '')
            if not api_key:
                raise ValueError("ANTHROPIC_API_KEY environment variable not set")
            
            self.config = ClaudeConfig(
                api_key=api_key,
                model="claude-3-sonnet-20240229",
                max_tokens=1000,
                temperature=0.7
            )
        
        # Initialize Claude client
        self.client = anthropic.Anthropic(api_key=self.config.api_key)
        self.async_client = anthropic.AsyncAnthropic(api_key=self.config.api_key)
    
    def generate_response(
        self,
        query: str,
        contexts: List[Dict],
        conversation_history: List[Dict] = None,
        domain: str = None
    ) -> Dict:
        """Generate response using Claude with retrieved contexts"""
        
        # Build the prompt
        prompt = self._build_prompt(query, contexts, domain)
        
        # Build messages
        messages = self._build_messages(prompt, conversation_history)
        
        try:
            # Call Claude API
            response = self.client.messages.create(
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
                system=self.config.system_prompt or self._get_default_system_prompt(domain),
                messages=messages
            )
            
            # Extract response
            answer = response.content[0].text if response.content else ""
            
            return {
                'answer': answer,
                'model': self.config.model,
                'usage': {
                    'input_tokens': response.usage.input_tokens if hasattr(response, 'usage') else 0,
                    'output_tokens': response.usage.output_tokens if hasattr(response, 'usage') else 0
                }
            }
            
        except Exception as e:
            print(f"Error calling Claude API: {e}")
            return {
                'answer': "I apologize, but I encountered an error while processing your request. Please try again.",
                'error': str(e)
            }
    
    async def generate_response_async(
        self,
        query: str,
        contexts: List[Dict],
        conversation_history: List[Dict] = None,
        domain: str = None
    ) -> Dict:
        """Async version of generate_response"""
        
        # Build the prompt
        prompt = self._build_prompt(query, contexts, domain)
        
        # Build messages
        messages = self._build_messages(prompt, conversation_history)
        
        try:
            # Call Claude API asynchronously
            response = await self.async_client.messages.create(
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
                system=self.config.system_prompt or self._get_default_system_prompt(domain),
                messages=messages
            )
            
            # Extract response
            answer = response.content[0].text if response.content else ""
            
            return {
                'answer': answer,
                'model': self.config.model,
                'usage': {
                    'input_tokens': response.usage.input_tokens if hasattr(response, 'usage') else 0,
                    'output_tokens': response.usage.output_tokens if hasattr(response, 'usage') else 0
                }
            }
            
        except Exception as e:
            print(f"Error calling Claude API: {e}")
            return {
                'answer': "I apologize, but I encountered an error while processing your request. Please try again.",
                'error': str(e)
            }
    
    async def generate_response_stream(
        self,
        query: str,
        contexts: List[Dict],
        conversation_history: List[Dict] = None,
        domain: str = None
    ) -> AsyncGenerator[str, None]:
        """Stream response from Claude"""
        
        # Build the prompt
        prompt = self._build_prompt(query, contexts, domain)
        
        # Build messages
        messages = self._build_messages(prompt, conversation_history)
        
        try:
            # Create streaming response
            async with self.async_client.messages.stream(
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                temperature=self.config.temperature,
                system=self.config.system_prompt or self._get_default_system_prompt(domain),
                messages=messages
            ) as stream:
                async for text in stream.text_stream:
                    yield text
                    
        except Exception as e:
            print(f"Error in Claude streaming: {e}")
            yield f"Error: {str(e)}"
    
    def _build_prompt(self, query: str, contexts: List[Dict], domain: str = None) -> str:
        """Build the prompt for Claude"""
        
        # Format contexts
        context_text = self._format_contexts(contexts)
        
        # Build prompt
        prompt = f"""Based on the following information from {domain or 'the website'}, please answer the user's question accurately and helpfully.

Context Information:
{context_text}

User Question: {query}

Instructions:
1. Answer based primarily on the provided context
2. If the context doesn't contain enough information, acknowledge this limitation
3. Be concise but comprehensive
4. Include relevant details from the context
5. If multiple perspectives exist in the context, present them fairly

Answer:"""
        
        return prompt
    
    def _format_contexts(self, contexts: List[Dict]) -> str:
        """Format contexts for the prompt"""
        
        if not contexts:
            return "No specific context available."
        
        formatted_contexts = []
        for i, ctx in enumerate(contexts, 1):
            # Handle different context structures
            if isinstance(ctx, dict):
                text = ctx.get('text', '')
                title = ctx.get('title', f'Context {i}')
                url = ctx.get('url', '')
                
                context_str = f"[{i}. {title}]"
                if url:
                    context_str += f" (Source: {url})"
                context_str += f"\n{text}\n"
                
                formatted_contexts.append(context_str)
            else:
                # Handle RerankResult or other objects
                text = getattr(ctx, 'text', str(ctx))
                title = getattr(ctx, 'title', f'Context {i}')
                url = getattr(ctx, 'url', '')
                
                context_str = f"[{i}. {title}]"
                if url:
                    context_str += f" (Source: {url})"
                context_str += f"\n{text}\n"
                
                formatted_contexts.append(context_str)
        
        return "\n".join(formatted_contexts)
    
    def _build_messages(self, prompt: str, conversation_history: List[Dict] = None) -> List[Dict]:
        """Build message list for Claude API"""
        
        messages = []
        
        # Add conversation history if provided
        if conversation_history:
            for msg in conversation_history[-10:]:  # Limit to last 10 messages
                role = msg.get('role', msg.get('type', 'user'))
                content = msg.get('content', '')
                
                # Map roles to Claude's expected format
                if role in ['user', 'human']:
                    messages.append({"role": "user", "content": content})
                elif role in ['assistant', 'ai', 'bot']:
                    messages.append({"role": "assistant", "content": content})
        
        # Add current prompt
        messages.append({"role": "user", "content": prompt})
        
        return messages
    
    def _get_default_system_prompt(self, domain: str = None) -> str:
        """Get default system prompt"""
        
        if domain:
            return f"""You are TitoBot, an intelligent AI assistant specialized in helping users navigate and understand content from {domain}. 
            
Your role is to:
- Provide accurate, helpful answers based on the website's content
- Guide users to relevant information and resources
- Maintain a friendly, professional tone
- Acknowledge when information is not available in the provided context
- Suggest related topics or pages when appropriate

Always prioritize accuracy and cite sources when possible."""
        else:
            return """You are TitoBot, an intelligent AI assistant that helps users understand and navigate website content.
            
Your role is to:
- Provide accurate, helpful answers based on available information
- Maintain a friendly, professional tone
- Acknowledge limitations when information is not available
- Be concise but comprehensive in your responses"""


class ClaudeRAGClient(ClaudeClient):
    """Extended Claude client with RAG-specific features"""
    
    def __init__(self, config: ClaudeConfig = None):
        super().__init__(config)
        self.fact_checking_enabled = True
        self.citation_mode = True
    
    async def generate_rag_response(
        self,
        query: str,
        retrieved_chunks: List[Dict],
        reranked_chunks: List,
        domain: str = None,
        include_citations: bool = True
    ) -> Dict:
        """Generate RAG response with citations and fact-checking"""
        
        # Use reranked chunks if available, otherwise use retrieved chunks
        contexts = reranked_chunks if reranked_chunks else retrieved_chunks
        
        # Build enhanced prompt for RAG
        prompt = self._build_rag_prompt(query, contexts, domain, include_citations)
        
        # Generate response
        response = await self.generate_response_async(
            query=query,
            contexts=contexts,
            domain=domain
        )
        
        # Post-process response
        if include_citations:
            response['answer'] = self._add_citations(response['answer'], contexts)
        
        # Extract sources
        response['sources'] = self._extract_sources(contexts)
        
        return response
    
    def _build_rag_prompt(
        self,
        query: str,
        contexts: List,
        domain: str = None,
        include_citations: bool = True
    ) -> str:
        """Build RAG-specific prompt"""
        
        # Format contexts with numbers for citation
        context_text = ""
        for i, ctx in enumerate(contexts, 1):
            if hasattr(ctx, 'text'):  # RerankResult
                text = ctx.text
                title = ctx.title
            else:  # Dict
                text = ctx.get('text', '')
                title = ctx.get('title', f'Source {i}')
            
            context_text += f"[{i}] {title}\n{text}\n\n"
        
        citation_instruction = """
When answering, cite your sources using [1], [2], etc. to reference the context numbers above.
""" if include_citations else ""
        
        prompt = f"""You are answering questions about {domain or 'this website'} based on the following retrieved and ranked information:

{context_text}

User Question: {query}

Instructions:
1. Answer comprehensively based on the provided contexts
2. {citation_instruction}
3. If information is not in the context, clearly state this
4. Be accurate and factual
5. Organize your answer logically

Answer:"""
        
        return prompt
    
    def _add_citations(self, answer: str, contexts: List) -> str:
        """Add citation links to the answer"""
        
        # This is a simple implementation
        # In production, you might want more sophisticated citation extraction
        
        for i, ctx in enumerate(contexts, 1):
            url = getattr(ctx, 'url', None) or ctx.get('url', '')
            if url and f"[{i}]" in answer:
                # Could add hyperlinks or footnotes here
                pass
        
        return answer
    
    def _extract_sources(self, contexts: List) -> List[Dict]:
        """Extract source information from contexts"""
        
        sources = []
        for i, ctx in enumerate(contexts[:5], 1):  # Top 5 sources
            if hasattr(ctx, 'title'):  # RerankResult
                sources.append({
                    'number': i,
                    'title': ctx.title,
                    'url': ctx.url,
                    'relevance_score': getattr(ctx, 'final_score', 0)
                })
            else:  # Dict
                sources.append({
                    'number': i,
                    'title': ctx.get('title', f'Source {i}'),
                    'url': ctx.get('url', ''),
                    'relevance_score': ctx.get('final_score', ctx.get('combined_score', 0))
                })
        
        return sources


if __name__ == "__main__":
    # Example usage
    async def test_claude():
        client = ClaudeRAGClient()
        
        # Sample contexts
        contexts = [
            {
                'text': 'Python is a high-level programming language known for its simplicity.',
                'title': 'Python Overview',
                'url': 'https://example.com/python'
            }
        ]
        
        # Generate response
        response = await client.generate_rag_response(
            query="What is Python?",
            retrieved_chunks=contexts,
            reranked_chunks=[],
            domain="example.com",
            include_citations=True
        )
        
        print(f"Answer: {response['answer']}")
        print(f"Sources: {response['sources']}")
    
    # Run test
    asyncio.run(test_claude())