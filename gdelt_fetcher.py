import os
from google.cloud import bigquery
from datetime import datetime, timedelta
import asyncio
import aiohttp
from bs4 import BeautifulSoup
import google.generativeai as genai
from database import EventDatabase
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class GDELTFetcher:
    def __init__(self, api_key, project_id=None):
        self.api_key = api_key
        self.project_id = project_id
        self.db = EventDatabase()
        
        # Initialize Gemini
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-1.5-flash')
        
        # Initialize BigQuery client
        if project_id:
            self.bq_client = bigquery.Client(project=project_id)
        else:
            self.bq_client = bigquery.Client()
    
    def fetch_gdelt_events(self, limit=500):
        """Fetch the latest GDELT events from BigQuery"""
        query = f"""
        SELECT 
            GLOBALEVENTID as event_id,
            SQLDATE as event_date,
            Actor1Name as actor1_name,
            Actor2Name as actor2_name,
            EventCode as event_code,
            GoldsteinScale as goldstein_scale,
            NumMentions as num_mentions,
            NumSources as num_sources,
            NumArticles as num_articles,
            AvgTone as avg_tone,
            Actor1Geo_Lat as actor1_geo_lat,
            Actor1Geo_Long as actor1_geo_long,
            Actor2Geo_Lat as actor2_geo_lat,
            Actor2Geo_Long as actor2_geo_long,
            ActionGeo_Lat as action_geo_lat,
            ActionGeo_Long as action_geo_long,
            SOURCEURL as source_url
        FROM `gdelt-bq.gdeltv2.events`
        WHERE SOURCEURL IS NOT NULL
            AND SOURCEURL != ''
            AND (ActionGeo_Lat IS NOT NULL OR Actor1Geo_Lat IS NOT NULL OR Actor2Geo_Lat IS NOT NULL)
        ORDER BY DATEADDED DESC
        LIMIT {limit}
        """
        
        try:
            logger.info(f"Fetching {limit} events from GDELT BigQuery...")
            query_job = self.bq_client.query(query)
            results = query_job.result()
            
            events = []
            for row in results:
                event_data = {
                    'event_id': str(row.event_id),
                    'event_date': str(row.event_date),
                    'actor1_name': row.actor1_name,
                    'actor2_name': row.actor2_name,
                    'event_code': row.event_code,
                    'goldstein_scale': row.goldstein_scale,
                    'num_mentions': row.num_mentions,
                    'num_sources': row.num_sources,
                    'num_articles': row.num_articles,
                    'avg_tone': row.avg_tone,
                    'actor1_geo_lat': row.actor1_geo_lat,
                    'actor1_geo_long': row.actor1_geo_long,
                    'actor2_geo_lat': row.actor2_geo_lat,
                    'actor2_geo_long': row.actor2_geo_long,
                    'action_geo_lat': row.action_geo_lat,
                    'action_geo_long': row.action_geo_long,
                    'source_url': row.source_url
                }
                events.append(event_data)
            
            logger.info(f"Successfully fetched {len(events)} events")
            return events
            
        except Exception as e:
            logger.error(f"Error fetching GDELT events: {e}")
            return []
    
    async def fetch_url_content(self, session, url, timeout=10, max_retries=2):
        """Fetch content from a URL asynchronously with limited retry logic"""
        for attempt in range(max_retries):
            try:
                # Add delay between retries for non-429 errors
                if attempt > 0:
                    delay = 2  # Simple 2 second delay
                    logger.info(f"Retrying {url} after {delay} seconds (attempt {attempt + 1}/{max_retries})")
                    await asyncio.sleep(delay)
                
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as response:
                    if response.status == 200:
                        # Get the entire HTML content
                        html_content = await response.text()
                        
                        return {
                            'status': 'success',
                            'html_content': html_content,
                            'error': None
                        }
                    elif response.status == 429:
                        # Rate limited - don't retry, just return error
                        logger.warning(f"Rate limited (429) for {url}, not retrying")
                        return {
                            'status': 'error',
                            'html_content': None,
                            'error': 'HTTP 429 - Rate limited'
                        }
                    else:
                        return {
                            'status': 'error',
                            'html_content': None,
                            'error': f"HTTP {response.status}"
                        }
            except asyncio.TimeoutError:
                if attempt < max_retries - 1:
                    logger.warning(f"Timeout for {url}, retrying...")
                    continue
                return {
                    'status': 'error',
                    'html_content': None,
                    'error': 'Timeout'
                }
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"Error fetching {url}: {e}, retrying...")
                    continue
                return {
                    'status': 'error',
                    'html_content': None,
                    'error': str(e)
                }
        
        # Should not reach here, but just in case
        return {
            'status': 'error',
            'html_content': None,
            'error': 'Max retries exceeded'
        }
    
    async def summarize_content(self, event_data, html_content):
        """Summarize content using Gemini"""
        try:
            if not html_content:
                return "Summarization not available"
            
            # Truncate HTML content if needed
            truncated_html = html_content[:50000] if len(html_content) > 50000 else html_content
            
            prompt = f"""
            Please provide a concise summary of the following news article related to a GDELT event.
            You will receive the full HTML content of the webpage. Please extract the relevant information and provide a summary.
            
            Event Context:
            - Date: {event_data.get('event_date')}
            - Actor 1: {event_data.get('actor1_name', 'Unknown')}
            - Actor 2: {event_data.get('actor2_name', 'Unknown')}
            - Event Code: {event_data.get('event_code', 'Unknown')}
            - URL: {event_data.get('source_url')}
            
            Full HTML Content:
            {truncated_html}
            
            Please provide a 2-3 sentence summary focusing on the key facts and actors involved. If the content is not accessible or relevant, return "Summarization not available".
            """
            
            response = await asyncio.to_thread(self.model.generate_content, prompt)
            return response.text.strip() if response and response.text else "Summarization not available"
            
        except Exception as e:
            logger.error(f"Error summarizing content: {e}")
            return "Summarization not available"
    
    async def fetch_urls_async(self, events, progress_callback=None, max_concurrent=10):
        """Fetch URLs for events asynchronously without summarization"""
        # Create a semaphore to limit concurrent requests
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def fetch_with_semaphore(session, event):
            async with semaphore:
                return await self.fetch_single_url(session, event)
        
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=max_concurrent)
        ) as session:
            events_to_process = []
            
            for i, event in enumerate(events):
                # Skip if URL content already exists
                if self.db.check_summary_exists(event['event_id']):
                    logger.info(f"Skipping event {event['event_id']} - already has content")
                    continue
                
                # Store event in database
                self.db.insert_event(event)
                events_to_process.append(event)
                
                if progress_callback and i % 10 == 0:
                    progress_callback(i, len(events))
            
            # Process events in batches to avoid overwhelming servers
            batch_size = 20
            results = []
            
            for i in range(0, len(events_to_process), batch_size):
                batch = events_to_process[i:i + batch_size]
                batch_tasks = [fetch_with_semaphore(session, event) for event in batch]
                
                # Process batch and add small delay between batches
                batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)
                results.extend(batch_results)
                
                # Update progress
                if progress_callback:
                    progress_callback(min(i + batch_size, len(events)), len(events))
                
                # Add delay between batches to avoid rate limiting
                if i + batch_size < len(events_to_process):
                    await asyncio.sleep(1)  # 1 second delay between batches
            
            if progress_callback:
                progress_callback(len(events), len(events))
            
            return results
    
    async def fetch_single_url(self, session, event):
        """Fetch URL content for a single event without summarization"""
        try:
            # Validate event data
            if not event or not isinstance(event, dict):
                logger.error(f"Invalid event data: {event}")
                return {
                    'event_id': 'unknown',
                    'status': 'error',
                    'error': 'Invalid event data'
                }
            
            event_id = event.get('event_id', 'unknown')
            source_url = event.get('source_url')
            
            if not source_url:
                logger.error(f"No source URL for event {event_id}")
                return {
                    'event_id': event_id,
                    'status': 'error',
                    'error': 'No source URL'
                }
            
            # Fetch URL content
            url_content = await self.fetch_url_content(session, source_url)
            
            # Validate url_content
            if not url_content or not isinstance(url_content, dict):
                logger.error(f"Invalid URL content response for event {event_id}")
                url_content = {'status': 'error', 'html_content': None, 'error': 'Invalid response'}
            
            # Extract title from HTML for database storage
            title = ''
            html_content = url_content.get('html_content', '')
            if html_content:
                try:
                    soup = BeautifulSoup(html_content, 'lxml')
                    title_tag = soup.find('title')
                    title = title_tag.text.strip() if title_tag and title_tag.text else ''
                except Exception as e:
                    logger.warning(f"Error extracting title for event {event_id}: {e}")
            
            # Safely truncate HTML content for storage
            content_to_store = html_content[:2000] if html_content else ''
            
            # Store in database without summary
            self.db.insert_summary(
                event_id=event_id,
                url=source_url,
                title=title,
                content=content_to_store,
                summary='',  # Empty summary - will be filled later
                error_message=url_content.get('error')
            )
            
            return {
                'event_id': event_id,
                'status': 'success',
                'html_content': html_content
            }
            
        except Exception as e:
            logger.error(f"Error fetching URL for event {event.get('event_id', 'unknown') if event else 'unknown'}: {e}", exc_info=True)
            return {
                'event_id': event.get('event_id', 'unknown') if event else 'unknown',
                'status': 'error',
                'error': str(e)
            }
    
    async def summarize_events_async(self, progress_callback=None):
        """Summarize events that have URL content but no summaries"""
        try:
            # Get events that need summarization
            events_to_summarize = self.db.get_events_needing_summaries()
            
            if not events_to_summarize:
                logger.info("No events need summarization")
                return []
            
            logger.info(f"Found {len(events_to_summarize)} events to summarize")
            
            results = []
            for i, event in enumerate(events_to_summarize):
                try:
                    # Get the stored HTML content
                    html_content = event.get('content', '')
                    
                    # Summarize the content
                    summary = await self.summarize_content(event, html_content)
                    
                    # Update the summary in the database
                    self.db.update_summary(event['event_id'], summary)
                    
                    results.append({
                        'event_id': event['event_id'],
                        'status': 'success',
                        'summary': summary
                    })
                    
                    if progress_callback:
                        progress_callback(i + 1, len(events_to_summarize))
                    
                    # Small delay to avoid rate limiting
                    if i % 10 == 0 and i > 0:
                        await asyncio.sleep(1)
                        
                except Exception as e:
                    logger.error(f"Error summarizing event {event.get('event_id', 'unknown')}: {e}")
                    results.append({
                        'event_id': event.get('event_id', 'unknown'),
                        'status': 'error',
                        'error': str(e)
                    })
            
            return results
            
        except Exception as e:
            logger.error(f"Error in summarize_events_async: {e}")
            return []
    
    def run_fetch_urls(self, limit=500, progress_callback=None):
        """Fetch events and their URL content without summarization"""
        # Fetch events from BigQuery
        events = self.fetch_gdelt_events(limit)
        
        if not events:
            logger.warning("No events fetched from GDELT")
            return []
        
        # Fetch URL content asynchronously
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        results = loop.run_until_complete(self.fetch_urls_async(events, progress_callback))
        loop.close()
        
        return results
    
    def run_summarization(self, progress_callback=None):
        """Run summarization for events that have URL content"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        results = loop.run_until_complete(self.summarize_events_async(progress_callback))
        loop.close()
        
        return results
