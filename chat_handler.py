import google.generativeai as genai
from database import EventDatabase
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ChatHandler:
    def __init__(self, api_key):
        self.api_key = api_key
        self.db = EventDatabase()
        
        # Initialize Gemini
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-2.5-flash')
        
        # Initialize chat session
        self.chat_session = None
        self.context_loaded = False
        self.context_limit = 500
    
    def load_context(self, limit=500):
        """Load event summaries as context for the chat"""
        if self.context_loaded:
            return
        
        # Get summaries from database
        summaries = self.db.get_summaries_for_chat(limit=limit)
        
        if not summaries:
            logger.warning("No summaries found in database")
            return
        
        # Format context
        context_parts = ["Here are the recent GDELT events and their summaries:\n"]
        
        for summary in summaries:
            context_parts.append(f"""
Event ID: {summary['event_id']}
Date: {summary['event_date']}
Actors: {summary.get('actor1_name', 'Unknown')} - {summary.get('actor2_name', 'Unknown')}
Event Code: {summary.get('event_code', 'Unknown')}
URL: {summary['url']}
Title: {summary['title']}
Summary: {summary['summary']}
---
""")
        
        context = "\n".join(context_parts)
        
        # Create chat session with context
        self.chat_session = self.model.start_chat(
            history=[
                {
                    "role": "user",
                    "parts": [f"""You are an AI assistant helping users understand and analyze GDELT global events. 
                    You have access to summaries of recent global events from news sources.
                    When answering questions, cite specific events and provide source URLs when relevant.
                    Be factual and objective in your analysis.
                    
                    {context}
                    
                    Now you're ready to answer questions about these events."""]
                },
                {
                    "role": "model",
                    "parts": ["I understand. I have loaded information about recent global events from the GDELT database. I can help you analyze trends, find specific events, understand relationships between actors, and provide insights based on these news summaries. When relevant, I'll cite specific events and provide source URLs. How can I help you explore these global events?"]
                }
            ]
        )
        
        self.context_loaded = True
        logger.info(f"Loaded context with {len(summaries)} event summaries")
    
    def set_context_limit(self, limit):
        """Set the context limit and reset if different"""
        if self.context_limit != limit:
            self.context_limit = limit
            self.reset_chat()
    
    def get_response(self, user_message):
        """Get a response from the chat model"""
        try:
            # Ensure context is loaded with the current limit
            if not self.context_loaded:
                self.load_context(limit=self.context_limit)
            
            if not self.chat_session:
                return "Sorry, I couldn't load the event context. Please try again."
            
            # Get response from model
            response = self.chat_session.send_message(user_message)
            return response.text
            
        except Exception as e:
            logger.error(f"Error getting chat response: {e}")
            return f"Sorry, I encountered an error: {str(e)}"
    
    def reset_chat(self):
        """Reset the chat session"""
        self.chat_session = None
        self.context_loaded = False
        logger.info("Chat session reset")
