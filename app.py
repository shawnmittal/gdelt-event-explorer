import streamlit as st
import folium
from streamlit_folium import st_folium
import pandas as pd
from datetime import datetime
import os
from dotenv import load_dotenv
from gdelt_fetcher import GDELTFetcher
from chat_handler import ChatHandler
from database import EventDatabase
import time

# Load environment variables
load_dotenv()

# Page config
st.set_page_config(
    page_title="GDELT Event Explorer",
    page_icon="🌍",
    layout="wide"
)

# Initialize session state
if 'fetcher' not in st.session_state:
    api_key = os.getenv('GOOGLE_API_KEY')
    project_id = os.getenv('GOOGLE_CLOUD_PROJECT')
    
    if not api_key:
        st.error("Please set GOOGLE_API_KEY in your .env file")
        st.stop()
    
    st.session_state.fetcher = GDELTFetcher(api_key, project_id)
    st.session_state.chat_handler = ChatHandler(api_key)
    st.session_state.db = EventDatabase()

if 'events_loaded' not in st.session_state:
    st.session_state.events_loaded = False

if 'chat_messages' not in st.session_state:
    st.session_state.chat_messages = []

if 'event_map' not in st.session_state:
    st.session_state.event_map = {}

if 'num_events_to_fetch' not in st.session_state:
    st.session_state.num_events_to_fetch = 500

if 'num_events_for_chat' not in st.session_state:
    st.session_state.num_events_for_chat = 500

# Title and description
st.title("🌍 GDELT Global Event Explorer")
st.markdown("Explore recent global events with AI-powered summaries and interactive mapping")

# Sidebar
with st.sidebar:
    st.header("Controls")
    
    # Event fetch settings
    st.subheader("⚙️ Settings")
    
    num_events_to_fetch = st.number_input(
        "Number of events to fetch",
        min_value=10,
        max_value=1000,
        value=st.session_state.num_events_to_fetch,
        step=10,
        help="Number of latest GDELT events to fetch from BigQuery"
    )
    st.session_state.num_events_to_fetch = num_events_to_fetch
    
    num_events_for_chat = st.number_input(
        "Number of events for chat context",
        min_value=10,
        max_value=1000,
        value=st.session_state.num_events_for_chat,
        step=10,
        help="Number of event summaries to load as context for the chat AI"
    )
    st.session_state.num_events_for_chat = num_events_for_chat
    
    st.divider()
    
    # Fetch events button
    if st.button("🔄 Fetch Latest Events", type="primary"):
        with st.spinner(f"Fetching {num_events_to_fetch} events and their URLs..."):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            def update_progress(current, total):
                progress = current / total
                progress_bar.progress(progress)
                status_text.text(f"Fetching URL content for event {current} of {total}...")
            
            # Fetch events and URL content (without summarization)
            results = st.session_state.fetcher.run_fetch_urls(
                limit=num_events_to_fetch,
                progress_callback=update_progress
            )
            
            progress_bar.empty()
            status_text.empty()
            
            st.success(f"✅ Fetched {len(results)} events and their URL content!")
            st.session_state.events_loaded = True
            st.session_state.last_fetch_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            time.sleep(1)
            st.rerun()
    
    # Summarization button
    events_needing_summaries = st.session_state.db.get_events_needing_summaries()
    if len(events_needing_summaries) > 0:
        if st.button(f"🤖 Generate Summaries ({len(events_needing_summaries)} events)", type="secondary"):
            with st.spinner(f"Generating summaries for {len(events_needing_summaries)} events..."):
                progress_bar = st.progress(0)
                status_text = st.empty()
                
                def update_summary_progress(current, total):
                    progress = current / total
                    progress_bar.progress(progress)
                    status_text.text(f"Summarizing event {current} of {total}...")
                
                # Run summarization
                summary_results = st.session_state.fetcher.run_summarization(
                    progress_callback=update_summary_progress
                )
                
                progress_bar.empty()
                status_text.empty()
                
                successful_summaries = len([r for r in summary_results if r.get('status') == 'success'])
                st.success(f"✅ Generated {successful_summaries} summaries!")
                st.session_state.chat_handler.reset_chat()  # Reset chat to reload context
                time.sleep(1)
                st.rerun()
    
    st.divider()
    
    # Display stats - always fetch fresh from database
    st.header("📊 Statistics")
    
    # Create a container for stats that updates
    stats_container = st.container()
    
    with stats_container:
        # Get fresh data from database
        all_events = st.session_state.db.get_events_with_summaries()
        
        # Calculate statistics
        total_events = len(all_events)
        events_with_summaries = [e for e in all_events if e.get('summary') and e['summary'] != 'Summarization not available']
        successful_summaries = len(events_with_summaries)
        
        # Display metrics
        col1, col2 = st.columns(2)
        with col1:
            st.metric("Total Events", total_events)
        with col2:
            st.metric("Events with Summaries", successful_summaries)
        
        # Add success rate
        if total_events > 0:
            success_rate = (successful_summaries / total_events) * 100
            st.metric("Success Rate", f"{success_rate:.1f}%")
        
        # Add last update time if available
        if 'last_fetch_time' in st.session_state:
            st.caption(f"Last updated: {st.session_state.last_fetch_time}")

# Main content area with tabs
tab1, tab2 = st.tabs(["🗺️ Event Map", "💬 Chat with Events"])

with tab1:
    st.header("Interactive Event Map")
    
    if st.session_state.events_loaded or len(st.session_state.db.get_events_with_summaries()) > 0:
        # Get events from database
        events = st.session_state.db.get_events_with_summaries()
        
        if events:
            # Create map centered on world view
            m = folium.Map(location=[20, 0], zoom_start=2)
            
            # Clear event map
            st.session_state.event_map = {}
            
            # Add events to map
            event_count = 0
            for event in events:
                # Determine which coordinates to use
                lat, lon = None, None
                
                if event.get('action_geo_lat') and event.get('action_geo_long'):
                    lat, lon = event['action_geo_lat'], event['action_geo_long']
                elif event.get('actor1_geo_lat') and event.get('actor1_geo_long'):
                    lat, lon = event['actor1_geo_lat'], event['actor1_geo_long']
                elif event.get('actor2_geo_lat') and event.get('actor2_geo_long'):
                    lat, lon = event['actor2_geo_lat'], event['actor2_geo_long']
                
                if lat and lon:
                    # Store event data by coordinates
                    coord_key = f"{lat},{lon}"
                    st.session_state.event_map[coord_key] = event
                    
                    # Create popup content
                    popup_html = f"""
                    <div style="width: 450px;">
                        <h4 style="margin-bottom: 10px;">Event Details</h4>
                        <p><b>Date:</b> {event.get('event_date', 'Unknown')}</p>
                        <p><b>Actors:</b> {event.get('actor1_name', 'Unknown')} - {event.get('actor2_name', 'Unknown')}</p>
                        <p><b>Event Code:</b> {event.get('event_code', 'Unknown')}</p>
                        <p><b>Goldstein Scale:</b> {event.get('goldstein_scale', 'N/A')}</p>
                        <p><b>Tone:</b> {event.get('avg_tone', 'N/A')}</p>
                        <hr>
                        <p><b>Summary:</b></p>
                        <p style="text-align: justify;">{event.get('summary', 'No summary available')}</p>
                        <hr>
                        <p><a href="{event.get('source_url', '#')}" target="_blank">View Source</a></p>
                    </div>
                    """
                    
                    # Determine marker color based on Goldstein scale
                    goldstein = event.get('goldstein_scale', 0)
                    if goldstein is not None:
                        if goldstein < -5:
                            color = 'red'
                        elif goldstein < 0:
                            color = 'orange'
                        elif goldstein == 0:
                            color = 'gray'
                        elif goldstein < 5:
                            color = 'lightgreen'
                        else:
                            color = 'green'
                    else:
                        color = 'gray'
                    
                    # Add marker
                    folium.Marker(
                        location=[lat, lon],
                        popup=folium.Popup(popup_html, max_width=500),
                        tooltip=f"{event.get('actor1_name', 'Unknown')} - {event.get('actor2_name', 'Unknown')}",
                        icon=folium.Icon(color=color, icon='info-sign')
                    ).add_to(m)
                    
                    event_count += 1
            
            # Display map
            st.info(f"Showing {event_count} events on the map. Click on markers to see event details and summaries.")
            
            # Legend
            st.markdown("""
            **Legend (Goldstein Scale):**
            🔴 Very Negative (< -5) | 
            🟠 Negative (-5 to 0) | 
            ⚪ Neutral (0) | 
            🟢 Positive (0 to 5) | 
            🟢 Very Positive (> 5)
            """)
            
            # Render map with a key to maintain state
            map_data = st_folium(
                m, 
                height=600, 
                width=None, 
                returned_objects=["last_object_clicked"],
                key="event_map",
                use_container_width=True
            )
            
            # Show clicked event details below map
            if map_data['last_object_clicked']:
                clicked_obj = map_data['last_object_clicked']
                if clicked_obj:
                    # Get coordinates from the clicked object
                    if 'lat' in clicked_obj and 'lng' in clicked_obj:
                        lat = clicked_obj['lat']
                        lng = clicked_obj['lng']
                        coord_key = f"{lat},{lng}"
                        
                        # Find the event data
                        if coord_key in st.session_state.event_map:
                            event = st.session_state.event_map[coord_key]
                            
                            st.markdown("### Selected Event Details")
                            
                            col1, col2 = st.columns(2)
                            
                            with col1:
                                st.markdown("**Event Information**")
                                st.write(f"📅 **Date:** {event.get('event_date', 'Unknown')}")
                                st.write(f"👥 **Actors:** {event.get('actor1_name', 'Unknown')} - {event.get('actor2_name', 'Unknown')}")
                                st.write(f"🏷️ **Event Code:** {event.get('event_code', 'Unknown')}")
                                st.write(f"📊 **Goldstein Scale:** {event.get('goldstein_scale', 'N/A')}")
                                st.write(f"🎭 **Tone:** {event.get('avg_tone', 'N/A')}")
                            
                            with col2:
                                st.markdown("**Event Metrics**")
                                st.write(f"📰 **Mentions:** {event.get('num_mentions', 'N/A')}")
                                st.write(f"📡 **Sources:** {event.get('num_sources', 'N/A')}")
                                st.write(f"📄 **Articles:** {event.get('num_articles', 'N/A')}")
                            
                            st.markdown("**Summary**")
                            summary = event.get('summary', 'No summary available')
                            if summary and summary != 'Summarization not available':
                                st.info(summary)
                            else:
                                st.warning("No summary available for this event")
                            
                            if event.get('source_url'):
                                st.markdown(f"🔗 [View Original Article]({event.get('source_url')})")
        else:
            st.warning("No events found in the database. Click 'Fetch Latest Events' to load data.")
    else:
        st.info("Click 'Fetch Latest Events' in the sidebar to load event data.")

with tab2:
    st.header("Chat with Event Summaries")
    
    if len(st.session_state.db.get_summaries_for_chat()) > 0:
        # Set the context limit for the chat handler
        st.session_state.chat_handler.set_context_limit(st.session_state.num_events_for_chat)
        
        st.markdown(f"Ask questions about the events, trends, or specific topics. The AI has access to the most recent {st.session_state.num_events_for_chat} event summaries.")
        
        # Chat interface
        chat_container = st.container()
        
        # Display chat messages
        with chat_container:
            for message in st.session_state.chat_messages:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])
        
        # Chat input
        if prompt := st.chat_input("Ask about the events..."):
            # Add user message
            st.session_state.chat_messages.append({"role": "user", "content": prompt})
            
            with st.chat_message("user"):
                st.markdown(prompt)
            
            # Get AI response
            with st.chat_message("assistant"):
                with st.spinner("Thinking..."):
                    response = st.session_state.chat_handler.get_response(prompt)
                    st.markdown(response)
            
            # Add assistant message
            st.session_state.chat_messages.append({"role": "assistant", "content": response})
        
        # Clear chat button
        if st.button("🗑️ Clear Chat"):
            st.session_state.chat_messages = []
            st.session_state.chat_handler.reset_chat()
            st.rerun()
    else:
        st.warning("No event summaries found. Please fetch events first to enable chat functionality.")

# Footer
st.markdown("---")
st.markdown("Data source: [GDELT Project](https://www.gdeltproject.org/) | Powered by Google Gemini 2.5 Flash")
