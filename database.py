import sqlite3
from datetime import datetime
import json

class EventDatabase:
    def __init__(self, db_path="gdelt_events.db"):
        self.db_path = db_path
        self.init_database()
    
    def init_database(self):
        """Initialize the SQLite database with required tables"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Create events table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                event_date TEXT,
                actor1_name TEXT,
                actor2_name TEXT,
                event_code TEXT,
                goldstein_scale REAL,
                num_mentions INTEGER,
                num_sources INTEGER,
                num_articles INTEGER,
                avg_tone REAL,
                actor1_geo_lat REAL,
                actor1_geo_long REAL,
                actor2_geo_lat REAL,
                actor2_geo_long REAL,
                action_geo_lat REAL,
                action_geo_long REAL,
                source_url TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Create summaries table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id TEXT,
                url TEXT,
                title TEXT,
                content TEXT,
                summary TEXT,
                error_message TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (event_id) REFERENCES events (event_id)
            )
        ''')
        
        # Create indices for better performance
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_event_date ON events(event_date)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_event_id ON summaries(event_id)')
        
        conn.commit()
        conn.close()
    
    def insert_event(self, event_data):
        """Insert or update an event in the database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT OR REPLACE INTO events (
                event_id, event_date, actor1_name, actor2_name, event_code,
                goldstein_scale, num_mentions, num_sources, num_articles, avg_tone,
                actor1_geo_lat, actor1_geo_long, actor2_geo_lat, actor2_geo_long,
                action_geo_lat, action_geo_long, source_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            event_data.get('event_id'),
            event_data.get('event_date'),
            event_data.get('actor1_name'),
            event_data.get('actor2_name'),
            event_data.get('event_code'),
            event_data.get('goldstein_scale'),
            event_data.get('num_mentions'),
            event_data.get('num_sources'),
            event_data.get('num_articles'),
            event_data.get('avg_tone'),
            event_data.get('actor1_geo_lat'),
            event_data.get('actor1_geo_long'),
            event_data.get('actor2_geo_lat'),
            event_data.get('actor2_geo_long'),
            event_data.get('action_geo_lat'),
            event_data.get('action_geo_long'),
            event_data.get('source_url')
        ))
        
        conn.commit()
        conn.close()
    
    def insert_summary(self, event_id, url, title, content, summary, error_message=None):
        """Insert a summary for an event"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO summaries (event_id, url, title, content, summary, error_message)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (event_id, url, title, content, summary, error_message))
        
        conn.commit()
        conn.close()
    
    def get_events_with_summaries(self, limit=500):
        """Get events with their summaries"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                e.*,
                s.url,
                s.title,
                s.summary,
                s.error_message
            FROM events e
            LEFT JOIN summaries s ON e.event_id = s.event_id
            ORDER BY e.event_date DESC
            LIMIT ?
        ''', (limit,))
        
        columns = [description[0] for description in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))
        
        conn.close()
        return results
    
    def get_summaries_for_chat(self, limit=500):
        """Get summaries for chat context"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
#  WHERE s.summary IS NOT NULL AND s.summary != 'Summarization not available'

        cursor.execute('''
            SELECT 
                e.event_id,
                e.event_date,
                e.actor1_name,
                e.actor2_name,
                e.event_code,
                s.url,
                s.title,
                s.summary
            FROM events e
            INNER JOIN summaries s ON e.event_id = s.event_id
            WHERE s.summary IS NOT NULL AND s.summary != 'Summarization not available' AND s.summary != ''
            ORDER BY e.event_date DESC
            LIMIT ?
        ''', (limit,))
        
        columns = [description[0] for description in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))
        
        conn.close()
        return results
    
    def check_event_exists(self, event_id):
        """Check if an event already exists in the database"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('SELECT COUNT(*) FROM events WHERE event_id = ?', (event_id,))
        count = cursor.fetchone()[0]
        
        conn.close()
        return count > 0
    
    def check_summary_exists(self, event_id):
        """Check if a summary already exists for an event"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('SELECT COUNT(*) FROM summaries WHERE event_id = ?', (event_id,))
        count = cursor.fetchone()[0]
        
        conn.close()
        return count > 0
    
    def get_events_needing_summaries(self):
        """Get events that have content but no summaries"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                e.*,
                s.content,
                s.url
            FROM events e
            INNER JOIN summaries s ON e.event_id = s.event_id
            WHERE (s.summary IS NULL OR s.summary = '')
            AND s.content IS NOT NULL
            AND s.content != ''
            AND s.error_message IS NULL
            ORDER BY e.event_date DESC
        ''')
        
        columns = [description[0] for description in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))
        
        conn.close()
        return results
    
    def update_summary(self, event_id, summary):
        """Update the summary for an event"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute('''
            UPDATE summaries
            SET summary = ?
            WHERE event_id = ?
        ''', (summary, event_id))
        
        conn.commit()
        conn.close()
