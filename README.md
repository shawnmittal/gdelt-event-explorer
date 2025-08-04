# GDELT Event Explorer

A Streamlit application that fetches and visualizes global events from the GDELT BigQuery public dataset, with AI-powered summarization and interactive chat capabilities.

## Features

- **Asynchronous Event Fetching**: Pulls the last 500 events from GDELT BigQuery dataset
- **Web Scraping**: Uses requests and BeautifulSoup to extract content from event URLs
- **AI Summarization**: Leverages Google's Gemini 2.0 Flash to summarize event articles
- **Interactive Map**: Displays events on a Leaflet map with clickable tooltips showing summaries
- **Chat Interface**: Chat with event summaries using Gemini's long context window
- **SQLite Storage**: Persists event data and summaries locally

## Prerequisites

1. **Google Cloud Project**: You need a Google Cloud project with BigQuery API enabled
2. **Google API Key**: For accessing Gemini AI
3. **Python 3.8+**: Required for running the application

## Installation

1. Clone the repository:
```bash
git clone <repository-url>
cd dod-cio-demo-testing
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up environment variables:
```bash
cp .env.example .env
```

Edit `.env` and add your credentials:
```
GOOGLE_API_KEY=your_gemini_api_key_here
```

4. Set up Google Cloud authentication (if not already done):
```bash
gcloud auth application-default login
```

## Usage

1. Run the Streamlit application:
```bash
streamlit run app.py
```

2. Open your browser to `http://localhost:8501`

3. Click "Fetch Latest Events" in the sidebar to load data

4. Click "Get Summaries" in the sidebar to start creating summaries

5. Explore events on the interactive map or chat with the AI about the events

## Features in Detail

### Event Map
- Color-coded markers based on Goldstein scale (conflict/cooperation measure)
- Click markers to view event details and AI-generated summaries
- Links to original news sources

### Chat Interface
- Ask questions about trends, specific events, or actors
- AI has context of user specified number of events, starting with most recent
- Provides source URLs when citing specific events

### Data Storage
- SQLite database stores events and summaries
- Avoids re-processing already summarized events
- Persistent across application restarts

## Architecture

- **`app.py`**: Main Streamlit application
- **`gdelt_fetcher.py`**: Handles BigQuery queries and async URL processing
- **`chat_handler.py`**: Manages AI chat functionality
- **`database.py`**: SQLite database operations
- **`requirements.txt`**: Python dependencies

## Error Handling

- Invalid URLs (404/403) return "Summarization not available"
- Timeout protection for URL fetching
- Graceful handling of API errors

## Notes

- The application fetches events with geographic coordinates for map display
- Processing 500 events may take several minutes on first run
- Subsequent runs only process new events not in the database
