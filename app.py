import os
import re
import uuid
import csv
import hashlib
from datetime import datetime

import streamlit as st

from openai import OpenAI

try:
    from icalendar import Calendar as iCal
except ImportError:
    iCal = None

from auth import clear_user_session, init_auth_db, register_user, verify_user
from config import (
    CHAT_MODELS,
    DEFAULT_SEARCH_RADIUS_KM,
    DEFAULT_TOP_N_LISTINGS,
    EMBEDDING_MODELS,
)
from database import (
    add_favorite,
    delete_maintenance_request,
    delete_rent_reminder,
    delete_viewing_request,
    init_tenancy_db,
    load_user_favorites,
    load_user_maintenance_requests,
    load_user_rent_reminders,
    load_user_viewing_requests,
    remove_favorite,
    save_maintenance_request,
    save_rent_reminder,
    save_viewing_request,
    update_maintenance_request,
    update_rent_reminder,
    update_viewing_request,
)
from forms import ICALENDAR_AVAILABLE, generate_icalendar, send_email, show_maintenance_form, show_rent_reminder_form
from property_service import get_host_info, get_property_by_id, search_properties
from rag import (
    answer_contract_question,
    build_qa_chain,
    build_rag_system,
    classify_query,
    faiss_index_path,
    load_cached_vectorstore,
    parse_pdf_bytes,
    reconstruct_doc_chunks,
)

# Initialize authentication database
init_auth_db()

init_tenancy_db()

# =============================================================================
# ⚙️ PAGE CONFIGURATION
# =============================================================================
st.set_page_config(
    page_title="Tenancy Assistant",
    page_icon="🏠",
    layout="wide"
)

# =============================================================================
# 🎨 CUSTOM CSS
# =============================================================================
st.markdown("""
<style>
    /* Hide Streamlit default elements */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    
    /* Remove default padding */
    .block-container {
        padding-top: 1rem;
        padding-bottom: 0rem;
    }
    
    .main-header {
        font-size: 2.5rem;
        font-weight: bold;
        margin-bottom: 0.5rem;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .sub-header {
        font-size: 1.1rem;
        color: #666;
        margin-bottom: 2rem;
    }
    .chat-message {
        padding: 1.5rem;
        border-radius: 0.5rem;
        margin-bottom: 1rem;
    }
    .user-message {
        background-color: #e3f2fd;
        border-left: 4px solid #2196F3;
    }
    .assistant-message {
        background-color: #f5f5f5;
        border-left: 4px solid #9c27b0;
    }
    .form-container {
        background-color: #f8f9fa;
        padding: 1.5rem;
        border-radius: 0.5rem;
        margin: 1rem 0;
        border: 1px solid #dee2e6;
    }
    .citation-box {
        background-color: #fff3cd;
        border-left: 4px solid #ffc107;
        padding: 1rem;
        margin: 1rem 0;
        border-radius: 0.3rem;
    }
    .rouge-score {
        background-color: #d1ecf1;
        border-left: 4px solid #0c5460;
        padding: 0.8rem;
        margin: 0.5rem 0;
        border-radius: 0.3rem;
        font-size: 0.9rem;
    }
    .auth-container {
        max-width: 450px;
        margin: 2rem auto;
        padding: 2.5rem;
        background-color: #ffffff;
        border-radius: 15px;
        box-shadow: 0 8px 16px rgba(0, 0, 0, 0.1);
    }
    .auth-title {
        font-size: 2rem;
        font-weight: bold;
        text-align: center;
        margin-bottom: 2rem;
        background: linear-gradient(90deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .stButton button {
        border-radius: 8px;
    }
</style>
""", unsafe_allow_html=True)

# =============================================================================
# 🔐 AUTHENTICATION STATE
# =============================================================================
if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "username" not in st.session_state:
    st.session_state.username = None
if "show_register" not in st.session_state:
    st.session_state.show_register = False

# =============================================================================
# 🔐 LOGIN & REGISTRATION PAGES
# =============================================================================
def show_login_page():
    """Display login page"""
    st.markdown('<div class="auth-container">', unsafe_allow_html=True)
    st.markdown('<div class="auth-title">🏠 Login to Tenancy Assistant</div>', unsafe_allow_html=True)
    
    with st.form("login_form"):
        username = st.text_input("Username", placeholder="Enter your username")
        password = st.text_input("Password", type="password", placeholder="Enter your password")
        
        col1, col2 = st.columns(2)
        with col1:
            submit = st.form_submit_button("🔓 Login", use_container_width=True)
        with col2:
            register = st.form_submit_button("📝 Register", use_container_width=True)
        
        if submit:
            if not username or not password:
                st.error("❌ Please fill in all fields")
            else:
                try:
                    is_valid_user = verify_user(username, password)
                except RuntimeError as e:
                    st.error(f"❌ {e}")
                    is_valid_user = False

                if is_valid_user:
                    clear_user_session(st.session_state)
                    st.session_state.authenticated = True
                    st.session_state.username = username
                    st.success(f"✅ Welcome back, {username}!")
                    st.rerun()
                else:
                    st.error("❌ Invalid username or password")
        
        if register:
            st.session_state.show_register = True
            st.rerun()
    
    st.markdown('</div>', unsafe_allow_html=True)

def show_register_page():
    """Display registration page"""
    st.markdown('<div class="auth-container">', unsafe_allow_html=True)
    st.markdown('<div class="auth-title">📝 Create New Account</div>', unsafe_allow_html=True)
    
    with st.form("register_form"):
        username = st.text_input("Username", placeholder="Enter username (3-20 characters)")
        email = st.text_input("Email", placeholder="Enter your email address")
        password = st.text_input("Password", type="password", placeholder="Enter password (at least 6 characters)")
        password_confirm = st.text_input("Confirm Password", type="password", placeholder="Re-enter your password")
        
        col1, col2 = st.columns(2)
        with col1:
            submit = st.form_submit_button("✅ Register", use_container_width=True)
        with col2:
            back = st.form_submit_button("← Back to Login", use_container_width=True)
        
        if submit:
            # Validation
            if not username or not email or not password or not password_confirm:
                st.error("❌ Please fill in all fields")
            elif len(username) < 3 or len(username) > 20:
                st.error("❌ Username must be between 3-20 characters")
            elif len(password) < 6:
                st.error("❌ Password must be at least 6 characters")
            elif password != password_confirm:
                st.error("❌ Passwords do not match")
            elif not re.match(r"[^@]+@[^@]+\.[^@]+", email):
                st.error("❌ Please enter a valid email address")
            else:
                success, message = register_user(username, email, password)
                if success:
                    st.success(message)
                    st.info("✅ Please return to the login page to sign in")
                    st.session_state.show_register = False
                else:
                    st.error(message)
        
        if back:
            st.session_state.show_register = False
            st.rerun()
    
    st.markdown('</div>', unsafe_allow_html=True)

# =============================================================================
# CHECK AUTHENTICATION
# =============================================================================
if not st.session_state.authenticated:
    if st.session_state.show_register:
        show_register_page()
    else:
        show_login_page()
    st.stop()

# =============================================================================
# MAIN APPLICATION (Original Code Continues Here)
# =============================================================================

# Add logout button in sidebar
with st.sidebar:
    st.markdown(f"### 👤 Welcome, {st.session_state.username}!")
    if st.button("🚪 Logout", use_container_width=True):
        clear_user_session(st.session_state)
        st.rerun()
    st.markdown("---")

# Display main header
st.markdown('<div class="main-header">🏠 Tenancy Assistant</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-header">Your AI-powered assistant for tenancy questions, property search, and tenant services</div>',
    unsafe_allow_html=True
)

# =============================================================================
# 🔧 SESSION STATE INITIALIZATION
# =============================================================================
# Load persisted user data from SQLite on first run (survives page refresh)
if "user_data_loaded" not in st.session_state:
    _u = st.session_state.username
    st.session_state.favorites = load_user_favorites(_u)
    st.session_state.viewing_requests = load_user_viewing_requests(_u)
    st.session_state.maintenance_requests = load_user_maintenance_requests(_u)
    st.session_state.rent_reminders = load_user_rent_reminders(_u)
    st.session_state.user_data_loaded = True

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "favorites" not in st.session_state:
    st.session_state.favorites = []
if "viewing_requests" not in st.session_state:
    st.session_state.viewing_requests = []
if "maintenance_requests" not in st.session_state:
    st.session_state.maintenance_requests = []
if "rent_reminders" not in st.session_state:
    st.session_state.rent_reminders = []
if "vectorstore" not in st.session_state:
    st.session_state.vectorstore = None
if "qa_chain" not in st.session_state:
    st.session_state.qa_chain = None
if "doc_chunks" not in st.session_state:
    st.session_state.doc_chunks = []
if "current_contract_hash" not in st.session_state:
    st.session_state.current_contract_hash = None
if "current_contract_name" not in st.session_state:
    st.session_state.current_contract_name = None
if "show_maintenance_form" not in st.session_state:
    st.session_state.show_maintenance_form = False
if "show_reminder_form" not in st.session_state:
    st.session_state.show_reminder_form = False

# =============================================================================
# =============================================================================
# SMTP CONFIGURATION
# =============================================================================
SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_FROM = os.getenv("SMTP_FROM", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_USE_SSL = SMTP_PORT == 465
SMTP_CONFIG = {
    "server": SMTP_SERVER,
    "port": SMTP_PORT,
    "from": SMTP_FROM,
    "password": SMTP_PASS,
    "use_ssl": SMTP_USE_SSL,
}

# =============================================================================
# 🎨 SIDEBAR
# =============================================================================
with st.sidebar:
    st.header("⚙️ Settings")

    default_key = os.environ.get("OPENAI_API_KEY", "")
    api_key_input = st.text_input(
        "OpenAI API Key (sk-...)",
        type="password",
        value=default_key
    )
    st.caption("💡 Prefer OPENAI_API_KEY as an environment variable")

    MODEL_EMBED = st.selectbox(
        "Embedding model",
        EMBEDDING_MODELS,
        index=0
    )
    MODEL_CHAT = st.selectbox(
        "Chat model",
        CHAT_MODELS,
        index=0
    )

    temperature = st.slider("Temperature", 0.0, 1.0, 0.2, 0.05)
    top_k = st.slider("Top-K chunks", 1, 10, 6, 1)
    top_n_listings = st.slider("Max properties to show", 1, 20, DEFAULT_TOP_N_LISTINGS, 1)
    max_distance_km = st.slider("Max distance (km)", 0.5, 15.0, DEFAULT_SEARCH_RADIUS_KM, 0.5)
    debug_mode = st.toggle("Debug mode", value=False, help="Show intent routing, citations, ROUGE, and RAGAS diagnostics.")

    st.markdown("---")

    st.markdown("### 📊 Statistics")
    st.metric("Favorites", len(st.session_state.favorites))
    st.metric("Viewing Requests", len(st.session_state.viewing_requests))
    st.metric("Maintenance Requests", len(st.session_state.maintenance_requests))
    st.metric("Rent Reminders", len(st.session_state.rent_reminders))

    if st.session_state.vectorstore is not None:
        chunks_count = len(st.session_state.doc_chunks)
        st.success(f"✅ Contract: {chunks_count} chunks")
    else:
        st.info("📄 No contract uploaded")

    st.markdown("---")
    st.markdown("### 📧 Email")
    if SMTP_FROM:
        st.write(f"From: {SMTP_FROM}")
    else:
        st.warning("SMTP_FROM not configured. Email functionality disabled.")

if not api_key_input:
    st.warning("⚠️ Please provide your OpenAI API key.")
    st.stop()

os.environ["OPENAI_API_KEY"] = api_key_input
client = OpenAI(api_key=api_key_input)

# =============================================================================
# 🏠 PROPERTY DISPLAY
# =============================================================================
def display_property_card(prop, distance=None, location_name=None, key_suffix="main"):
    prop_id = str(prop[0])
    daily_price = prop[7]
    monthly_price = daily_price * 30
    host_name = prop[9]

    is_favorited = prop_id in st.session_state.favorites
    fav_emoji = "⭐" if is_favorited else "🏠"

    with st.expander(f"{fav_emoji} {prop[1][:60]}... - ${monthly_price:,.0f}/month", expanded=False):
        col_info, col_actions = st.columns([2, 1])

        with col_info:
            st.markdown("### 📍 Location")
            st.markdown(f"**Neighborhood:** {prop[3]}, {prop[2]}")

            if distance is not None and location_name:
                st.markdown(f"**Distance:** {distance:.2f} km from {location_name}")

            st.markdown(f"[🗺️ Google Maps](https://www.google.com/maps?q={prop[4]},{prop[5]})")

            st.markdown("### 💰 Pricing")
            st.markdown(f"**Daily:** ${daily_price}/night")
            st.markdown(f"**Monthly:** ${monthly_price:,.0f}/month")
            st.markdown(f"**Minimum stay:** {prop[10]} nights")

            st.markdown("### 🏠 Details")
            st.markdown(f"**Room Type:** {prop[6]}")
            st.markdown(f"**Reviews:** {prop[8]}")

            st.markdown("### 👤 Host Information")
            st.markdown(f"**Host Name:** {host_name}")

            host_info = get_host_info(host_name)
            if host_info:
                # Initialize host details display state
                host_key = f"show_host_{prop_id}_{key_suffix}"
                if host_key not in st.session_state:
                    st.session_state[host_key] = False
                
                # Toggle button for host details
                button_label = "🔍 Hide Host Details" if st.session_state[host_key] else "🔍 View Host Details"
                if st.button(button_label, key=f"btn_{host_key}"):
                    st.session_state[host_key] = not st.session_state[host_key]
                    st.rerun()
                
                # Display host details if enabled
                if st.session_state[host_key]:
                    st.markdown("---")
                    col_host1, col_host2 = st.columns(2)
                    with col_host1:
                        st.metric("Total Listings", host_info['total_listings'])
                        st.metric("Avg Reviews", host_info['avg_reviews'])
                        st.metric("Avg Price/night", f"${host_info['avg_price']:.0f}")
                    with col_host2:
                        st.metric("Price Range", f"${host_info['min_price']:.0f} - ${host_info['max_price']:.0f}")
                        st.markdown(f"**Property Types:** {host_info['room_types']}")

                    if host_info['total_listings'] >= 10:
                        experience_level = "🌟🌟🌟 Experienced Superhost"
                    elif host_info['total_listings'] >= 5:
                        experience_level = "🌟🌟 Established Host"
                    else:
                        experience_level = "🌟 New Host"
                    st.markdown(f"**Experience Level:** {experience_level}")
                    st.markdown("---")
            else:
                st.info("Host information not available")

        with col_actions:
            st.markdown("### 🎯 Actions")

            if is_favorited:
                if st.button("💔 Remove", key=f"unfav_{prop_id}_{key_suffix}", use_container_width=True):
                    st.session_state.favorites.remove(prop_id)
                    remove_favorite(st.session_state.username, prop_id)
                    st.success("✅ Removed from favorites!")
                    st.rerun()
            else:
                if st.button("⭐ Add to Favorites", key=f"fav_{prop_id}_{key_suffix}", use_container_width=True):
                    if prop_id not in st.session_state.favorites:
                        st.session_state.favorites.append(prop_id)
                        add_favorite(st.session_state.username, prop_id)
                    st.success(f"✅ Added to favorites!")
                    st.balloons()

            if st.button("📅 Schedule Viewing", key=f"schedule_{prop_id}_{key_suffix}", use_container_width=True):
                st.session_state[f"booking_open_{prop_id}_{key_suffix}"] = True
                st.rerun()

        if st.session_state.get(f"booking_open_{prop_id}_{key_suffix}", False):
            st.markdown("---")
            st.markdown("### 📅 Schedule a Viewing")

            with st.form(key=f"form_{prop_id}_{key_suffix}"):
                col1, col2 = st.columns(2)

                with col1:
                    name = st.text_input("Your Name*")
                    email = st.text_input("Email*")
                    phone = st.text_input("Phone")

                with col2:
                    date = st.date_input("Preferred Date*")
                    time = st.selectbox("Time*",
                                        ["Morning (9am-12pm)", "Afternoon (12pm-3pm)",
                                         "Evening (3pm-6pm)", "Flexible"])
                    duration = st.selectbox("Rental Duration",
                                            ["1-3 months", "3-6 months", "6-12 months", "1+ year"])

                notes = st.text_area("Notes (optional)")

                col_submit, col_cancel = st.columns(2)

                with col_submit:
                    submitted = st.form_submit_button("📤 Submit", use_container_width=True, type="primary")

                with col_cancel:
                    cancelled = st.form_submit_button("❌ Cancel", use_container_width=True)

                if cancelled:
                    st.session_state[f"booking_open_{prop_id}_{key_suffix}"] = False
                    st.rerun()

                if submitted:
                    if name and email and date:
                        request = {
                            "id": str(uuid.uuid4())[:8],
                            "property_id": prop_id,
                            "property_name": prop[1],
                            "name": name,
                            "email": email,
                            "phone": phone,
                            "date": str(date),
                            "time": time,
                            "duration": duration,
                            "notes": notes,
                            "status": "Pending",
                            "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        }

                        st.session_state.viewing_requests.append(request)
                        save_viewing_request(st.session_state.username, request)

                        # Send confirmation email
                        email_subject = f"Viewing Appointment Confirmed - Request #{request['id']}"
                        email_body = f"""
                        <html>
                        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                            <div style="max-width: 600px; margin: 0 auto; padding: 20px; border: 1px solid #ddd; border-radius: 10px;">
                                <h2 style="color: #667eea; border-bottom: 2px solid #667eea; padding-bottom: 10px;">
                                    🏠 Viewing Appointment Confirmed
                                </h2>
                                
                                <p>Dear {name},</p>
                                
                                <p>Your property viewing appointment has been successfully scheduled!</p>
                                
                                <div style="background-color: #f8f9fa; padding: 15px; border-radius: 5px; margin: 20px 0;">
                                    <h3 style="margin-top: 0; color: #667eea;">📋 Appointment Details:</h3>
                                    <p><strong>Request ID:</strong> {request['id']}</p>
                                    <p><strong>Property:</strong> {request['property_name']}</p>
                                    <p><strong>Date:</strong> {request['date']}</p>
                                    <p><strong>Time:</strong> {request['time']}</p>
                                    <p><strong>Duration:</strong> {request['duration']}</p>
                                    {f"<p><strong>Phone:</strong> {phone}</p>" if phone else ""}
                                    {f"<p><strong>Notes:</strong> {notes}</p>" if notes else ""}
                                </div>
                                
                                <p><strong>Status:</strong> <span style="color: #ffc107;">⏳ Pending</span></p>
                                
                                <p>The property owner will review your request and contact you soon to confirm the viewing.</p>
                                
                                <p style="margin-top: 30px;">
                                    Best regards,<br>
                                    <strong>Tenancy Assistant Team</strong>
                                </p>
                            </div>
                        </body>
                        </html>
                        """
                        
                        send_email(email, email_subject, email_body, SMTP_CONFIG)
                        
                        st.success(f"✅ Viewing request submitted! ID: {request['id']}")
                        st.info("📧 Confirmation email sent to your address.")
                        st.session_state[f"booking_open_{prop_id}_{key_suffix}"] = False
                        st.balloons()
                        st.rerun()
                    else:
                        st.error("⚠️ Please fill in required fields (Name, Email, Date)")

# =============================================================================
# 🗣️ MAIN CHAT INTERFACE
# =============================================================================
st.markdown("---")

tab1, tab2 = st.tabs(["💬 Chat Assistant", "📊 My Dashboard"])

with tab1:
    st.header("💬 Chat with Your Tenancy Assistant")

    col_upload, col_reload, col_clear = st.columns([3, 1, 1])

    with col_upload:
        uploaded_file = st.file_uploader(
            "📄 Upload your tenancy contract (PDF)",
            type=["pdf"],
            help="Upload your contract to ask questions about its terms"
        )

    with col_reload:
        if st.button("🔄 Reload Contract", use_container_width=True):
            st.session_state.vectorstore = None
            st.session_state.qa_chain = None
            st.session_state.doc_chunks = []
            st.session_state.current_contract_hash = None
            st.session_state.current_contract_name = None
            st.success("Contract cache cleared. Upload a PDF to rebuild the index.")

    with col_clear:
        if st.button("🗑️ Clear Chat", use_container_width=True):
            st.session_state.chat_history = []
            st.rerun()

    if uploaded_file:
        pdf_bytes = uploaded_file.getvalue()
        pdf_hash = hashlib.md5(pdf_bytes).hexdigest()[:12]
        faiss_path = faiss_index_path(st.session_state.username, pdf_hash)
        needs_reload = (
            st.session_state.vectorstore is None
            or st.session_state.current_contract_hash != pdf_hash
        )

        if needs_reload:
            if st.session_state.current_contract_hash and st.session_state.current_contract_hash != pdf_hash:
                st.session_state.chat_history = []

            if os.path.exists(faiss_path):
                with st.spinner("⚡ Loading saved contract index..."):
                    try:
                        vectorstore = load_cached_vectorstore(faiss_path, model_embed=MODEL_EMBED)
                        qa_chain = build_qa_chain(vectorstore, model_chat=MODEL_CHAT, temperature=temperature, top_k=top_k)
                        doc_chunks = reconstruct_doc_chunks(vectorstore)
                        st.session_state.vectorstore = vectorstore
                        st.session_state.qa_chain = qa_chain
                        st.session_state.doc_chunks = doc_chunks
                        st.session_state.current_contract_hash = pdf_hash
                        st.session_state.current_contract_name = uploaded_file.name
                        st.success(f"✅ Contract loaded from cache! {len(doc_chunks)} chunks.")
                    except Exception as e:
                        st.warning(f"⚠️ Cache load failed ({e}), re-processing...")
                        pages = parse_pdf_bytes(pdf_bytes)
                        if pages:
                            vectorstore, qa_chain, doc_chunks = build_rag_system(
                                pages,
                                model_embed=MODEL_EMBED,
                                model_chat=MODEL_CHAT,
                                temperature=temperature,
                                top_k=top_k,
                                save_path=faiss_path,
                            )
                            st.session_state.vectorstore = vectorstore
                            st.session_state.qa_chain = qa_chain
                            st.session_state.doc_chunks = doc_chunks
                            st.session_state.current_contract_hash = pdf_hash
                            st.session_state.current_contract_name = uploaded_file.name
                            st.success(f"✅ Contract processed! {len(doc_chunks)} chunks indexed.")
            else:
                with st.spinner("🔄 Processing your contract..."):
                    pages = parse_pdf_bytes(pdf_bytes)
                    if pages:
                        vectorstore, qa_chain, doc_chunks = build_rag_system(
                            pages,
                            model_embed=MODEL_EMBED,
                            model_chat=MODEL_CHAT,
                            temperature=temperature,
                            top_k=top_k,
                            save_path=faiss_path,
                        )
                        st.session_state.vectorstore = vectorstore
                        st.session_state.qa_chain = qa_chain
                        st.session_state.doc_chunks = doc_chunks
                        st.session_state.current_contract_hash = pdf_hash
                        st.session_state.current_contract_name = uploaded_file.name
                        st.success(f"✅ Contract processed and saved! {len(doc_chunks)} chunks indexed.")
                    else:
                        st.error("❌ Failed to process PDF")
        elif st.session_state.current_contract_name:
            st.caption(f"Current contract: {st.session_state.current_contract_name}")

    for msg in st.session_state.chat_history:
        role = msg["role"]
        content = msg["content"]

        if role == "user":
            st.markdown(f'<div class="chat-message user-message">👤 <strong>You:</strong><br>{content}</div>',
                        unsafe_allow_html=True)
        else:
            st.markdown(f'<div class="chat-message assistant-message">🤖 <strong>Assistant:</strong><br>{content}</div>',
                        unsafe_allow_html=True)

            if debug_mode and "citations" in msg and msg["citations"]:
                with st.expander("📚 References from Contract", expanded=False):
                    for i, citation in enumerate(msg["citations"], 1):
                        st.markdown(f'<div class="citation-box">', unsafe_allow_html=True)
                        st.markdown(f"**Reference {i} (Page {citation['page']}):**")
                        st.markdown(f"_{citation['preview']}_")
                        st.markdown('</div>', unsafe_allow_html=True)

            if debug_mode and "rouge_scores" in msg and msg["rouge_scores"] and "error" not in msg["rouge_scores"]:
                with st.expander("📊 Answer Quality Metric (ROUGE-L Precision)", expanded=False):
                    st.markdown('<div class="rouge-score">', unsafe_allow_html=True)
                    rouge_l_precision = msg["rouge_scores"]["ROUGE-L-Precision"]
                    
                    # Display ROUGE-L Precision with 3-tier color coding
                    if rouge_l_precision > 0.6:
                        st.success(f"✅ **ROUGE-L Precision: {rouge_l_precision:.4f}** (High)")
                        st.caption("Answer is well-grounded in source text")
                    elif rouge_l_precision >= 0.3:
                        st.info(f"🟡 **ROUGE-L Precision: {rouge_l_precision:.4f}** (Medium)")
                        st.caption("Answer partially uses source text")
                    else:
                        st.warning(f"⚠️ **ROUGE-L Precision: {rouge_l_precision:.4f}** (Low)")
                        st.caption("Answer may not be well-grounded - please verify")
                    
                    st.markdown('</div>', unsafe_allow_html=True)
                    st.caption("💡 ROUGE-L Precision measures the longest common subsequence overlap between the answer and source text. Higher scores indicate better grounding in retrieved context.")

            ragas_scores = msg.get("ragas_scores", {})
            if debug_mode and ragas_scores and "error" not in ragas_scores and ragas_scores:
                with st.expander("🧪 RAGAS Evaluation (Faithfulness & Answer Relevancy)", expanded=False):
                    col_faith, col_rel = st.columns(2)
                    with col_faith:
                        faith = ragas_scores.get("faithfulness", None)
                        if faith is not None:
                            if faith >= 0.8:
                                st.success(f"✅ **Faithfulness: {faith:.4f}**")
                            elif faith >= 0.5:
                                st.info(f"🟡 **Faithfulness: {faith:.4f}**")
                            else:
                                st.warning(f"⚠️ **Faithfulness: {faith:.4f}**")
                            st.caption("How well the answer is supported by the retrieved context.")
                    with col_rel:
                        rel = ragas_scores.get("answer_relevancy", None)
                        if rel is not None:
                            if rel >= 0.8:
                                st.success(f"✅ **Answer Relevancy: {rel:.4f}**")
                            elif rel >= 0.5:
                                st.info(f"🟡 **Answer Relevancy: {rel:.4f}**")
                            else:
                                st.warning(f"⚠️ **Answer Relevancy: {rel:.4f}**")
                            st.caption("How relevant the answer is to the original question.")

            if "properties" in msg:
                st.markdown("### 🏠 Recommended Properties")
                distances = msg.get("distances", {})
                location_name = msg.get("location_name")
                for i, prop in enumerate(msg["properties"]):
                    prop_id = prop[0]
                    distance = distances.get(prop_id)
                    display_property_card(prop, distance, location_name, key_suffix=f"chat_{i}")

    if st.session_state.show_maintenance_form:
        show_maintenance_form(
            username=st.session_state.username,
            save_request=save_maintenance_request,
            smtp_config=SMTP_CONFIG,
        )

    if st.session_state.show_reminder_form:
        show_rent_reminder_form(
            username=st.session_state.username,
            vectorstore=st.session_state.vectorstore,
            save_reminder=save_rent_reminder,
            smtp_config=SMTP_CONFIG,
        )

    user_input = st.chat_input("💭 Ask me anything about your contract, search properties, or request services...")

    if user_input:
        st.session_state.chat_history.append({"role": "user", "content": user_input})

        has_contract = st.session_state.vectorstore is not None
        classification = classify_query(client, MODEL_CHAT, user_input, has_contract)
        query_type = classification["type"]

        if debug_mode:
            with st.expander("🔍 Intent Detection (Debug Info)", expanded=False):
                st.json(classification)

        if query_type == "contract_qa":
            if not has_contract:
                response = "📄 Please upload your tenancy contract first so I can answer your questions about it."
                st.session_state.chat_history.append({"role": "assistant", "content": response})
            else:
                with st.spinner("🔍 Searching contract..."):
                    result = answer_contract_question(st.session_state.qa_chain, user_input, include_debug_metrics=debug_mode)
                    response = result["answer"]
                    st.session_state.chat_history.append({
                        "role": "assistant",
                        "content": response,
                        "citations": result["citations"],
                        "rouge_scores": result["rouge_scores"],
                        "ragas_scores": result.get("ragas_scores", {}),
                    })

        elif query_type == "property_search":
            with st.spinner("🏘️ Searching properties..."):
                results, distances, location_name = search_properties(
                    user_input,
                    top_n=top_n_listings,
                    max_dist_km=max_distance_km
                )
                if results:
                    response = f"🏘️ I found {len(results)} properties"
                    if location_name:
                        response += f" near {location_name}"
                    response += " that match your search:"
                    st.session_state.chat_history.append({
                        "role": "assistant",
                        "content": response,
                        "properties": results,
                        "distances": distances,
                        "location_name": location_name
                    })
                else:
                    response = "😔 Sorry, I couldn't find any properties matching your criteria. Try adjusting your location or increasing the search distance."
                    st.session_state.chat_history.append({"role": "assistant", "content": response})

        elif query_type == "maintenance":
            response = "🔧 I'll help you submit a maintenance request. Please fill out the form below:"
            st.session_state.chat_history.append({"role": "assistant", "content": response})
            st.session_state.show_maintenance_form = True

        elif query_type == "rent_reminder":
            response = "💰 I'll help you set up a rent payment reminder. Please fill out the form below:"
            st.session_state.chat_history.append({"role": "assistant", "content": response})
            st.session_state.show_reminder_form = True

        else:
            try:
                completion = client.chat.completions.create(
                    model=MODEL_CHAT,
                    messages=[
                        {"role": "system", "content": "You are a helpful tenancy assistant. Be friendly and helpful."},
                        {"role": "user", "content": user_input}
                    ],
                    temperature=0.7
                )
                response = completion.choices[0].message.content
            except Exception as e:
                response = f"I'm having trouble processing your request. Error: {str(e)}"

            st.session_state.chat_history.append({"role": "assistant", "content": response})

        st.rerun()

# =============================================================================
# 📊 DASHBOARD TAB
# =============================================================================
with tab2:
    st.header("📊 My Dashboard")

    subtab1, subtab2, subtab3, subtab4 = st.tabs([
        "⭐ Favorites",
        "📅 Viewing Requests",
        "🔧 Maintenance",
        "💰 Rent Reminders"
    ])

    # SUB-TAB 1: FAVORITES
    with subtab1:
        st.subheader("⭐ My Favorite Properties")

        if not st.session_state.favorites:
            st.info("❤️ No favorites yet. Start searching and add properties to your favorites!")
        else:
            st.success(f"You have {len(st.session_state.favorites)} favorite(s)")

            for prop_id in st.session_state.favorites:
                prop = get_property_by_id(prop_id)
                if prop:
                    display_property_card(prop, key_suffix=f"fav_{prop_id}")
                else:
                    st.warning(f"⚠️ Property {prop_id} not found in database")

    # SUB-TAB 2: VIEWING REQUESTS
    with subtab2:
        st.subheader("📅 Viewing Request History")

        if not st.session_state.viewing_requests:
            st.info("📭 No viewing requests yet. Schedule one from the property search!")
        else:
            st.success(f"You have {len(st.session_state.viewing_requests)} request(s)")

            for i, req in enumerate(st.session_state.viewing_requests):
                status_color = {
                    "Pending": "🟡",
                    "Confirmed": "🟢",
                    "Completed": "✅",
                    "Cancelled": "⚫"
                }.get(req["status"], "⚪")

                with st.expander(
                    f"{status_color} {req['property_name'][:50]}... - {req['date']} ({req['status']})",
                    expanded=False
                ):
                    col1, col2 = st.columns(2)

                    with col1:
                        st.markdown("### 📋 Request Details")
                        st.markdown(f"**Request ID:** {req['id']}")
                        st.markdown(f"**Property:** {req['property_name']}")
                        st.markdown(f"**Name:** {req['name']}")
                        st.markdown(f"**Email:** {req['email']}")
                        if req.get('phone'):
                            st.markdown(f"**Phone:** {req['phone']}")

                    with col2:
                        st.markdown("### 📅 Schedule")
                        st.markdown(f"**Date:** {req['date']}")
                        st.markdown(f"**Time:** {req['time']}")
                        st.markdown(f"**Duration:** {req['duration']}")
                        st.markdown(f"**Status:** {status_color} {req['status']}")
                        st.markdown(f"**Submitted:** {req['submitted_at']}")

                    if req.get('notes'):
                        st.markdown("### 📝 Notes")
                        st.text(req['notes'])

                    col_status, col_delete = st.columns([3, 1])

                    with col_status:
                        new_status = st.selectbox(
                            "Update Status",
                            ["Pending", "Confirmed", "Completed", "Cancelled"],
                            index=["Pending", "Confirmed", "Completed", "Cancelled"].index(req["status"]),
                            key=f"status_{req['id']}"
                        )
                        if new_status != req["status"]:
                            if st.button("💾 Save Status", key=f"save_{req['id']}"):
                                st.session_state.viewing_requests[i]["status"] = new_status
                                update_viewing_request(st.session_state.viewing_requests[i])
                                st.success(f"Status updated to: {new_status}")
                                st.rerun()

                    with col_delete:
                        if st.button("🗑️ Delete", key=f"delete_{i}"):
                            delete_viewing_request(req['id'])
                            st.session_state.viewing_requests.pop(i)
                            st.rerun()

            st.markdown("---")
            if st.button("💾 Export to CSV"):
                import io
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow([
                    "Request ID", "Property", "Name", "Email", "Phone",
                    "Date", "Time", "Duration", "Status", "Notes", "Submitted"
                ])
                for req in st.session_state.viewing_requests:
                    writer.writerow([
                        req['id'], req['property_name'], req['name'], req['email'],
                        req.get('phone', ''), req['date'], req['time'],
                        req['duration'], req['status'], req.get('notes', ''),
                        req['submitted_at']
                    ])
                st.download_button("⬇️ Download CSV", buf.getvalue(), "viewing_requests.csv", "text/csv")

    # SUB-TAB 3: MAINTENANCE HISTORY
    with subtab3:
        st.subheader("🔧 Maintenance Request History")

        if not st.session_state.maintenance_requests:
            st.info("📭 No maintenance requests yet. Submit one from the Chat Assistant!")
        else:
            st.success(f"You have {len(st.session_state.maintenance_requests)} request(s)")

            for i, req in enumerate(st.session_state.maintenance_requests):
                status_color = {
                    "Pending": "🟡",
                    "In Progress": "🔵",
                    "Completed": "🟢",
                    "Cancelled": "⚫"
                }.get(req["status"], "⚪")

                with st.expander(
                    f"{status_color} {req['type']} - {req['property_address'][:40]}... ({req['submitted_at'].split()[0]})",
                    expanded=False
                ):
                    col1, col2 = st.columns(2)

                    with col1:
                        st.markdown("### 📋 Request Details")
                        st.markdown(f"**Request ID:** {req['id']}")
                        st.markdown(f"**Property:** {req['property_address']}")
                        st.markdown(f"**Type:** {req['type']}")
                        st.markdown(f"**Urgency:** {req['urgency']}")
                        st.markdown(f"**Status:** {status_color} {req['status']}")

                    with col2:
                        st.markdown("### 📅 Schedule")
                        st.markdown(f"**Preferred Date:** {req['preferred_date']}")
                        st.markdown(f"**Preferred Time:** {req['preferred_time']}")
                        st.markdown(f"**Contact Email:** {req['email']}")
                        st.markdown(f"**Submitted:** {req['submitted_at']}")

                    st.markdown("### 📝 Description")
                    st.text(req['description'])

                    if req['photos']:
                        st.markdown("### 📸 Photos")
                        # Initialize photo display state for each maintenance request
                        if f"show_photo_{req['id']}" not in st.session_state:
                            st.session_state[f"show_photo_{req['id']}"] = {}
                        
                        # Display photo buttons and images
                        cols = st.columns(min(len(req['photos']), 4))
                        for idx, photo_path in enumerate(req['photos']):
                            with cols[idx % 4]:
                                # Toggle button for photo display
                                photo_key = f"photo_{req['id']}_{idx}"
                                is_showing = st.session_state[f"show_photo_{req['id']}"].get(photo_key, False)
                                photo_label = os.path.basename(photo_path)
                                
                                button_label = "🖼️ Hide Photo" if is_showing else f"🖼️ {photo_label}"
                                if st.button(button_label, key=f"btn_{photo_key}"):
                                    st.session_state[f"show_photo_{req['id']}"][photo_key] = not is_showing
                                    st.rerun()
                                
                                # Display photo if enabled
                                if st.session_state[f"show_photo_{req['id']}"].get(photo_key, False):
                                    try:
                                        if os.path.exists(photo_path):
                                            st.image(photo_path, use_container_width=True, caption=photo_label)
                                        else:
                                            st.info(f"📄 File: {photo_path}")
                                    except Exception as e:
                                        st.warning(f"⚠️ Cannot display: {photo_path}")

                    col_status, col_delete = st.columns([3, 1])

                    with col_status:
                        new_status = st.selectbox(
                            "Update Status",
                            ["Pending", "In Progress", "Completed", "Cancelled"],
                            index=["Pending", "In Progress", "Completed", "Cancelled"].index(req["status"]),
                            key=f"status_{req['id']}"
                        )
                        if new_status != req["status"]:
                            if st.button("💾 Save Status", key=f"save_status_{req['id']}"):
                                st.session_state.maintenance_requests[i]["status"] = new_status
                                update_maintenance_request(st.session_state.maintenance_requests[i])
                                st.success(f"Status updated to: {new_status}")
                                st.rerun()

                    with col_delete:
                        if st.button("🗑️ Delete", key=f"delete_maint_{i}"):
                            delete_maintenance_request(req['id'])
                            st.session_state.maintenance_requests.pop(i)
                            st.rerun()

            st.markdown("---")
            if st.button("💾 Export Maintenance History"):
                import io
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow([
                    "Request ID", "Property", "Type", "Urgency", "Status",
                    "Preferred Date", "Preferred Time", "Email", "Description",
                    "Photos", "Submitted"
                ])
                for req in st.session_state.maintenance_requests:
                    writer.writerow([
                        req['id'], req['property_address'], req['type'],
                        req['urgency'], req['status'], req['preferred_date'],
                        req['preferred_time'], req['email'], req['description'],
                        "; ".join(req['photos']), req['submitted_at']
                    ])
                st.download_button(
                    "⬇️ Download CSV",
                    buf.getvalue(),
                    "maintenance_history.csv",
                    "text/csv"
                )

    # SUB-TAB 4: REMINDER HISTORY
    with subtab4:
        st.subheader("💰 Rent Reminder History")

        if not st.session_state.rent_reminders:
            st.info("📭 No rent reminders set yet. Create one from the Chat Assistant!")
        else:
            st.success(f"You have {len(st.session_state.rent_reminders)} reminder(s)")

            for i, reminder in enumerate(st.session_state.rent_reminders):
                status_icon = "🟢" if reminder["status"] == "Active" else "⚫"

                with st.expander(
                    f"{status_icon} ${reminder['rent_amount']}/month - Due Day {reminder['due_date']} ({reminder['property_address'][:40]}...)",
                    expanded=False
                ):
                    col1, col2 = st.columns(2)

                    with col1:
                        st.markdown("### 💰 Payment Details")
                        st.markdown(f"**Reminder ID:** {reminder['id']}")
                        st.markdown(f"**Property:** {reminder['property_address']}")
                        st.markdown(f"**Monthly Rent:** ${reminder['rent_amount']}")
                        st.markdown(f"**Due Date:** Day {reminder['due_date']} of each month")
                        st.markdown(f"**Status:** {status_icon} {reminder['status']}")

                    with col2:
                        st.markdown("### 📧 Reminder Settings")
                        st.markdown(f"**Email:** {reminder['email']}")
                        reminder_days_str = ", ".join([f"{d} days" for d in sorted(reminder['reminder_days'])])
                        st.markdown(f"**Remind Before:** {reminder_days_str}")
                        st.markdown(f"**Duration:** {reminder.get('reminder_duration', 'N/A')} months")
                        st.markdown(f"**Next Reminder:** {reminder['next_reminder']}")
                        st.markdown(f"**Created:** {reminder['created_at']}")

                    if reminder['landlord_info']:
                        st.markdown("### 🏦 Landlord/Payment Info")
                        st.text(reminder['landlord_info'])

                    if reminder['notes']:
                        st.markdown("### 📝 Notes")
                        st.text(reminder['notes'])

                    # iCalendar Export Button
                    st.markdown("---")
                    if ICALENDAR_AVAILABLE:
                        if st.button("📅 Download iCalendar (.ics)", key=f"ical_{reminder['id']}", use_container_width=True):
                            ics_data = generate_icalendar(reminder)
                            if ics_data:
                                st.download_button(
                                    label="⬇️ Download Calendar File",
                                    data=ics_data,
                                    file_name=f"rent_reminder_{reminder['id']}.ics",
                                    mime="text/calendar",
                                    key=f"ical_download_{reminder['id']}",
                                    use_container_width=True
                                )
                                st.success("✅ Click above to download the .ics file and import it into your calendar app!")
                                st.info("📱 Import this file into Google Calendar, Outlook, Apple Calendar, or any other calendar application.")
                            else:
                                st.error("Failed to generate iCalendar file")
                    else:
                        st.warning("📅 iCalendar export requires 'icalendar' package. Install with: pip install icalendar")

                    col_status, col_delete = st.columns([3, 1])

                    with col_status:
                        new_status = st.selectbox(
                            "Status",
                            ["Active", "Paused", "Cancelled"],
                            index=["Active", "Paused", "Cancelled"].index(reminder["status"]),
                            key=f"reminder_status_{reminder['id']}"
                        )
                        if new_status != reminder["status"]:
                            if st.button("💾 Save Status", key=f"save_reminder_status_{reminder['id']}"):
                                st.session_state.rent_reminders[i]["status"] = new_status
                                update_rent_reminder(st.session_state.rent_reminders[i])
                                st.success(f"Reminder status updated to: {new_status}")
                                st.rerun()

                    with col_delete:
                        if st.button("🗑️ Delete", key=f"delete_reminder_{i}"):
                            delete_rent_reminder(reminder['id'])
                            st.session_state.rent_reminders.pop(i)
                            st.rerun()

            st.markdown("---")
            st.markdown("### 📤 Export Options")
            
            col_csv, col_ical = st.columns(2)
            
            with col_csv:
                if st.button("💾 Export to CSV", use_container_width=True):
                    import io
                    buf = io.StringIO()
                    writer = csv.writer(buf)
                    writer.writerow([
                        "Reminder ID", "Property", "Rent Amount", "Due Date",
                        "Reminder Email", "Reminder Days Before", "Duration (Months)", "Next Reminder",
                        "Landlord Info", "Status", "Notes", "Created"
                    ])
                    for reminder in st.session_state.rent_reminders:
                        writer.writerow([
                            reminder['id'], reminder['property_address'],
                            reminder['rent_amount'], reminder['due_date'],
                            reminder['email'],
                            "; ".join([str(d) for d in reminder['reminder_days']]),
                            reminder.get('reminder_duration', 'N/A'),
                            reminder['next_reminder'], reminder['landlord_info'],
                            reminder['status'], reminder['notes'], reminder['created_at']
                        ])
                    st.download_button(
                        "⬇️ Download CSV",
                        buf.getvalue(),
                        "rent_reminders.csv",
                        "text/csv",
                        use_container_width=True
                    )
            
            with col_ical:
                if ICALENDAR_AVAILABLE:
                    if st.button("📅 Export All to iCalendar", use_container_width=True):
                        # Create a combined calendar with all reminders
                        combined_cal = iCal()
                        combined_cal.add('prodid', '-//Tenancy Assistant//All Rent Reminders//EN')
                        combined_cal.add('version', '2.0')
                        combined_cal.add('calscale', 'GREGORIAN')
                        combined_cal.add('method', 'PUBLISH')
                        combined_cal.add('x-wr-calname', 'All Rent Reminders')
                        combined_cal.add('x-wr-timezone', 'UTC')
                        
                        for reminder in st.session_state.rent_reminders:
                            # Generate events for this reminder and add to combined calendar
                            single_cal_bytes = generate_icalendar(reminder)
                            if single_cal_bytes:
                                # Parse the generated calendar and extract events
                                single_cal = iCal.from_ical(single_cal_bytes)
                                for component in single_cal.walk():
                                    if component.name == "VEVENT":
                                        combined_cal.add_component(component)
                        
                        combined_ics = combined_cal.to_ical()
                        st.download_button(
                            "⬇️ Download Combined Calendar",
                            combined_ics,
                            "all_rent_reminders.ics",
                            "text/calendar",
                            use_container_width=True
                        )
                        st.success("✅ Click above to download all reminders as one calendar file!")
                else:
                    st.info("📅 Install 'icalendar' package for calendar export")

st.markdown("---")
